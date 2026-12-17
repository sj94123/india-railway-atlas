"""Offline bounded observation collector, NOT an attachment or routing builder.

No downloads, CLI, dispatch, output publication or positive routing verdict.
The caller must independently validate the exact local PBF pin and enforce
process memory/disk/time limits. Each scan must exhaust its input; exceptions
propagate and no report is returned on partial scans.
"""
import json
import re
from source_audit_83 import TARGETS, CONTROLS, BASELINE, OPERATORS, typed, insert, exact_stop_keys

MAX_ROWS=20000
MAX_MEMBERS=4096
MAX_REFS=250000
MAX_TAG_BYTES=8192
MAX_TOTAL_ROWS=40000
MAX_TOTAL_MEMBERS=250000
MAX_TOTAL_BYTES=32*1024*1024

# Names are a conservative conflict screen, not a source of new station identities.
NAME_TOKENS={'INDB':('indore',), 'DWX':('dewas',), 'RTM':('ratlam',),
             'NAD':('nagda',), 'NDLS':('new delhi',), 'BMT':('begumpet',)}
OTHER_MODES=('subway','light_rail','tram','monorail','funicular')

def mode_conflict(tags):
    return (tags.get('train')=='no' or tags.get('station') in OTHER_MODES
            or any(tags.get(k)=='yes' for k in OTHER_MODES))

def identity_conflict(code,tags):
    if code not in TARGETS:
        return False  # controls are kept as observations, not assigned target codes
    for field in ('ref','railway:ref','station:ref'):
        if field in tags and tags[field].strip().upper()!=code:
            return True
    # Only check English or ASCII names; preserve non-English names as raw evidence.
    name=tags.get('name:en') or tags.get('name','')
    if name and name.isascii():
        name=' '.join(re.findall(r'[a-z0-9]+',name.lower()))
        if not any(re.search(r'(?<![a-z0-9])'+re.escape(token)+r'(?![a-z0-9])',name)
                   for token in NAME_TOKENS[code]):
            return True
    return False

def require(ok, reason):
    if not ok:
        raise ValueError(reason)

def limited_insert(dest,row,budget):
    require(len(dest)<MAX_ROWS, 'retained row cap')
    require(sum(len(k.encode())+len(v.encode()) for k,v in row['tags'].items())<=MAX_TAG_BYTES,
            'retained tag bytes cap')
    require(len(row.get('members',[]))<=MAX_MEMBERS, 'relation member cap')
    require(len(row.get('nodes',[]))<=MAX_MEMBERS, 'way node cap')
    # Bound aggregate retained payload, not just unique refs or one collection.
    # Serialized size is a payload bound, not an RSS measurement.
    size=len(json.dumps(row,ensure_ascii=False,separators=(',',':')).encode())
    count=len(row.get('members',[]))+len(row.get('nodes',[]))
    require(budget['rows']+1<=MAX_TOTAL_ROWS,'aggregate retained row cap')
    require(budget['members']+count<=MAX_TOTAL_MEMBERS,'aggregate member cap')
    require(budget['bytes']+size<=MAX_TOTAL_BYTES,'aggregate retained byte cap')
    insert(dest,row)
    budget['rows']+=1
    budget['members']+=count
    budget['bytes']+=size

def refs(rows,field):
    out=set()
    for row in rows.values():
        for m in row.get(field,[]):
            out.add(typed(m) if field=='members' else 'n'+str(m))
            require(len(out)<=MAX_REFS, 'reference cap')
    return out

def collect(scan):
    """scan(kind) returns a NEW exhaustive iterable of normalized rows per pass.
    Store only bounded candidate objects, retaining raw member order and tags.
    No inferred station match or connectivity. Stop areas only direct membership.
    """
    wanted=set(TARGETS.values())|set(CONTROLS.values())
    areas={}; routes={}; ways={}; nodes={}; restrictions={}
    passes=[]
    budget={'rows':0,'members':0,'bytes':0}
    for row in scan('r'):
        if row['tags'].get('public_transport')=='stop_area' and any(
            typed(m) in wanted for m in row['members']):
            limited_insert(areas,row,budget)
    passes.append('stop-areas')
    area_refs=refs(areas,'members')
    candidates=wanted|area_refs
    for row in scan('n'):
        if typed(row) in candidates:
            limited_insert(nodes,row,budget)
    passes.append('station-and-stop-nodes')
    # Candidate stop membership only: do not credit absent or conflicting station objects.
    candidate_stops={key:sorted(set().union(*(exact_stop_keys(a,station,nodes)
                         for a in areas.values()))) for key,station in
                   {**TARGETS,**CONTROLS}.items()}
    stop_refs=set().union(*(set(v) for v in candidate_stops.values()))
    for row in scan('r'):
        t=row['tags']
        if typed(row)==BASELINE['route'] or (
            t.get('type')=='route' and t.get('route')=='train' and any(
                typed(m) in stop_refs|wanted for m in row['members'])):
            limited_insert(routes,row,budget)
    passes.append('train-route-relations')
    way_refs={k for k in refs(routes,'members')|candidates|set(BASELINE['knownWayVersions'])
              if k.startswith('w')}
    for row in scan('w'):
        if typed(row) in way_refs:
            limited_insert(ways,row,budget)
    passes.append('member-ways')
    node_refs=refs(ways,'nodes')|{k for k in refs(routes,'members') if k.startswith('n')}
    require(len(node_refs)<=MAX_REFS,'reference cap')
    # Only retain nodes needed by the selected ways/routes, not nationwide coordinates.
    expected_reread=set(nodes)&node_refs
    seen=set()
    for row in scan('n'):
        k=typed(row)
        if k not in node_refs:
            continue
        require(k not in seen, 'duplicate relevant node in incidence pass: '+k)
        seen.add(k)
        if k in nodes:
            require(nodes[k]==row, 'conflicting node across passes: '+k)
        else:
            limited_insert(nodes,row,budget)
    require(expected_reread<=seen,'missing expected cross-pass node reread')
    passes.append('way-incidence-nodes')
    # Retain potentially relevant restrictions verbatim. No claim of legality:
    # nested/missing members, implicit restrictions and way tags need further review.
    restriction_refs=way_refs|node_refs
    for row in scan('r'):
        t=row['tags']
        if (t.get('type','').startswith('restriction') or
            any(k=='restriction' or k.startswith('restriction:') for k in t)) and any(
                typed(m) in restriction_refs for m in row['members']):
            limited_insert(restrictions,row,budget)
    passes.append('restriction-relations')
    station_stops={}; station_status={}
    for code,key in {**TARGETS,**CONTROLS}.items():
        station=(nodes if key.startswith('n') else ways).get(key)
        tags=station['tags'] if station else {}
        valid=(station is not None and tags.get('railway') in ('station','halt')
               and not mode_conflict(tags) and not identity_conflict(code,tags)
               and tags.get('operator','') in (OPERATORS | {''}))
        station_stops[code]=[k for k in candidate_stops[code]
                             if not mode_conflict(nodes[k]['tags'])] if valid else []
        station_status[code]=('typed-station-observed' if valid else
                              'unknown-missing-station' if station is None else 'unknown-mode-or-identity')
    present=set(nodes)|set(ways)|set(areas)|set(routes)|set(restrictions)
    missing=sorted((way_refs|node_refs|wanted|area_refs|refs(routes,'members')|
                    refs(restrictions,'members'))-present)
    require(len(missing)<=MAX_REFS,'missing reference cap')
    return {'schema':'offline-collector-84-v1','scanPasses':passes,
            'stationStops':station_stops,'candidateStationStops':candidate_stops,
            'stationIdentityStatus':station_status,'retainedBudget':budget,'areas':areas,'routes':routes,
            'ways':ways,'nodes':nodes,'restrictions':restrictions,
            'missingReferences':missing,'restrictionStatus':'not-evaluated',
            'status':'observations-only'}

def pbf_scan(path,kind):
    """Sequential read of a local file; never enables a national location cache.
    Copy ephemeral osmium objects immediately. Requires pyosmium at runtime.
    Not yet validated against a real PBF fixture.
    """
    import osmium
    entity={'n':osmium.osm.NODE,'w':osmium.osm.WAY,'r':osmium.osm.RELATION}[kind]
    for obj in osmium.FileProcessor(path,entities=entity):
        row={'type':kind,'id':obj.id,'version':obj.version,'tags':dict(obj.tags),
             'timestamp':str(obj.timestamp)}
        if kind=='r':
            # Reject oversize relevant candidates in collect; don't silently truncate.
            row['members']=[{'type':m.type,'id':m.ref,'role':m.role} for m in obj.members]
        elif kind=='w':
            row['nodes']=[n.ref for n in obj.nodes]
        yield row
