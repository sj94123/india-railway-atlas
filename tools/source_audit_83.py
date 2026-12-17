"""Fresh source evidence primitives. Preparation only, no download/staging.
Exact typed relations and physical incidence are observations, never attachments.
"""
import hashlib
import json
import re
from itertools import permutations

TARGETS = dict(INDB='n560706957', DWX='n664210317', RTM='n747164567',
               NAD='w1363299986', NDLS='n6131069513', BMT='n343641073')
CONTROLS = dict(NDLS_METRO='n554257841', BMT_ROLE_CONFLICT='n2461447890',
                NAD_ALTERNATE='n7553582409')
BASELINE = {'route': 'r11137260', 'routeVersion':72, 'routeMembers':641,
            'knownWayVersions':{'w207567247':21,'w807749572':2,'w207559267':8},
            'knownIncidences':{'n7553684169':['w207567247',1],
                               'n7553582411':['w807749572',3],
                               'n7553582409':['w207559267',44]},
            'sourceTimestamp':'2026-12-13T21:20:59Z',
            'sourceSha256':'837238b8e182afb83821a2b4970079bd1504f887db7596455c2af00aa8e942e0'}
SUMMARY_CAP = 768 * 1024
PAIR_KEYS = {a+'>'+b for a,b in permutations(TARGETS,2)}
PIN_NAME = 'india-261215.osm.pbf'
STOPS = {'stop','stop_entry_only','stop_exit_only'}
OPERATORS = {'Indian Railways','Western Railway','Northern Railway','South Central Railway',
             'Central Railway','East Central Railway','Eastern Railway','North Western Railway',
             'North Central Railway','Southern Railway','South Eastern Railway',
             'South Western Railway','East Coast Railway','Northeast Frontier Railway',
             'North Eastern Railway','South East Central Railway','West Central Railway'}

def need(ok, msg):
    if not ok:
        raise ValueError(msg)

def typed(row):
    k = row['type'] + str(row['id'])
    need(re.fullmatch(r'[nwr][1-9][0-9]*',k), 'bad typed identity')
    return k

def insert(dest,row):
    k=typed(row)
    need(k not in dest and type(row['version']) is int and row['version']>0,
         'duplicate or invalid source version: '+k)
    dest[k]=row

def allowed_way(row):
    t=row['tags']
    return (t.get('railway')=='rail' and not t.get('service')
            and not any(t.get(k) for k in ('construction','proposed','disused','abandoned',
                'construction:railway','proposed:railway','disused:railway','abandoned:railway'))
            and t.get('access','yes') in ('yes','public')
            and t.get('gauge','1676')=='1676'
            and t.get('operator','') in (OPERATORS | {''})
            and t.get('railway:traffic_mode','') not in ('freight','industrial')
            and not any(k in t and t[k] not in ('yes','public')
                        for k in ('train','rail','railway:access','passenger')))

def orientations(member, way):
    """Whole way traversal only; never infer reverse if role/direction conflicts."""
    role=member['role']
    t=way['tags']
    if role not in ('','forward','backward') or not allowed_way(way):
        return []
    # Unknown or explicit conditional restrictions are not a positive.
    if any('conditional' in k for k in t) or t.get('oneway','no') not in ('no','yes','-1','0','1'):
        return []
    n=way['nodes']
    if len(n)<2 or len(set(n))!=len(n):
        return []
    result=[]
    if role!='backward' and t.get('oneway')!='-1':
        result.append((n,1))
    if role!='forward' and t.get('oneway') not in ('yes','1'):
        result.append((list(reversed(n)),-1))
    return result

def ordered_chain(members,ways,existing,first,last,route=None,restriction_nodes=None):
    """Return one unique ordered whole-way orientation and exact stop offsets.
    Shared endpoints only; interior crossing, repeats and ties do not pass.
    Even a positive does not establish dispatch restrictions or official ownership.
    """
    if first==last or not members or len(members)>4096:
        return {'status':'unknown','reason':'empty/oversize/same-stop'}
    if any(typed(m) not in ways for m in members):
        return {'status':'unknown','reason':'missing-way'}
    ids=[typed(m) for m in members]
    if len(set(ids))!=len(ids):
        return {'status':'unknown','reason':'repeated-route-way'}
    route_tags=(route or {}).get('tags',{})
    if route is not None and (route_tags.get('type')!='route' or route_tags.get('route')!='train'):
        return {'status':'unknown','reason':'route-mode-or-type-conflict'}
    if route_tags.get('public_transport:version')=='2' and any(m['role']!='' for m in members):
        return {'status':'unknown','reason':'ptv2-track-role-conflict'}
    # Each path is a bounded list of oriented way refs, not a new graph edge.
    paths=[[]]
    for member in members:
        w=ways[typed(member)]
        if any(n not in existing for n in w['nodes']):
            return {'status':'unknown','reason':'missing-node'}
        choices=orientations(member,w)
        if not choices:
            return {'status':'unknown','reason':'mode/access/direction/lifecycle-or-loop'}
        new=[]
        for path in paths:
            for nodes,sign in choices:
                if not path or path[-1][0][-1]==nodes[0]:
                    new.append(path+[(nodes,sign)])
                    if len(new)>32:
                        return {'status':'unknown','reason':'orientation-cap/ambiguity'}
        if not new:
            shared=any(set(path[-1][0]) & set(w['nodes']) for path in paths if path)
            if shared:
                return {'status':'unknown','reason':'unsupported-partial-way-or-direction-incidence'}
            return {'status':'negative','reason':'disconnected-ordered-way-endpoints'}
        paths=new
    valid=[]
    for path in paths:
        # Stop incidence must be on first and last ways, in route order.
        if first not in path[0][0] or last not in path[-1][0]:
            continue
        a=path[0][0].index(first); b=path[-1][0].index(last)
        if len(path)==1 and a>=b:
            continue
        if a==len(path[0][0])-1 or b==0:
            continue
        valid.append((path,a,b))
    if len(valid)!=1:
        return {'status':'unknown','reason':'missing-stop-incidence-or-tied-orientation',
                'orientationCount':len(valid)}
    path,a,b=valid[0]
    flat=list(path[0][0])
    for nodes,sign in path[1:]:
        flat.extend(nodes[1:])
    if len(set(flat))!=len(flat):
        return {'status':'unknown','reason':'repeated-node-across-ways'}
    for i in range(1,len(path)):
        left=ways[ids[i-1]]['tags']; right=ways[ids[i]]['tags']
        if any(left.get(k)!=right.get(k) for k in ('layer','bridge','tunnel','level')):
            return {'status':'unknown','reason':'shared-node-grade-conflict-or-transition'}
    if restriction_nodes is not None and set(flat) & set(restriction_nodes):
        return {'status':'unknown','reason':'restriction-context-requires-review'}
    return {'status':'positive-physical-observation',
            'startOrientedOffset':a,'endOrientedOffset':b,
            'startRawOffset':a if path[0][1]==1 else len(path[0][0])-1-a,
            'endRawOffset':b if path[-1][1]==1 else len(path[-1][0])-1-b,
            'routeEvidence':{'version':(route or {}).get('version'),
                             'type':route_tags.get('type'),'mode':route_tags.get('route'),
                             'schema':route_tags.get('public_transport:version')},
            'restrictionStatus':'not-evaluated' if restriction_nodes is None else 'no-supplied-node-conflict',
            'ways':[{'id':typed(m),'role':m['role'],'direction':p[1],
                     'version':ways[typed(m)]['version'],'nodes':p[0],
                     'rawGauge':ways[typed(m)]['tags'].get('gauge'),
                     'rawAccess':ways[typed(m)]['tags'].get('access'),
                     'policyAssumptions':[k+'-missing-not-verified' for k in ('gauge','access')
                                          if k not in ways[typed(m)]['tags']]}
                    for m,p in zip(members,path)]}

def exact_stop_keys(area, station, nodes):
    """Only explicit direct identity and typed stop_position; never nearby platforms."""
    if not any(typed(m)==station for m in area['members']):
        return set()
    keys=set()
    for m in area['members']:
        k=typed(m)
        if m['type']!='n' or m['role'] not in STOPS or k not in nodes:
            continue
        t=nodes[k]['tags']
        if (t.get('public_transport')=='stop_position' and t.get('train')=='yes'
                and t.get('subway')!='yes' and t.get('light_rail')!='yes'
                and t.get('operator','') in (OPERATORS | {''})):
            keys.add(k)
    return keys

def summary_bytes(report):
    payload=json.dumps(report,sort_keys=True,separators=(',',':'),allow_nan=False)
    # Prevent missing evidence from masquerading as a passed diagnostic.
    need(report.get('schema')=='fresh-source-evidence-v1', 'invalid report schema')
    for key,expected in (('targets',set(TARGETS)),('controls',set(CONTROLS)),('pairs',PAIR_KEYS)):
        rows=report.get(key)
        need(isinstance(rows,dict) and set(rows)==expected, 'incomplete '+key+' keyset')
        need(all(isinstance(row,dict) and row.get('status') in
                 ('positive-physical-observation','negative','unknown') for row in rows.values()),
             'missing explicit status in '+key)
    source=report.get('source',{})
    need(source.get('name')==PIN_NAME and
         re.fullmatch(r'[0-9a-f]{32}',source.get('providerMd5','')) and
         source.get('computedMd5')==source.get('providerMd5') and
         re.fullmatch(r'[0-9a-f]{64}',source.get('sha256','')) and
         type(source.get('bytes')) is int and 0<source['bytes']<=2**31 and
         source.get('headerTimestamp') and source.get('headerGenerator') and
         source.get('retrievedAt') and report.get('scanPasses'),
         'missing or inconsistent provenance')
    raw=('## Fresh source diagnostic (not routing acceptance)\n\n'+
         'SHA256 of JSON: '+hashlib.sha256(payload.encode()).hexdigest()+
         '\n\n'+'~~~json\n'+payload+'\n~~~\n').encode()
    need(len(raw)<=SUMMARY_CAP,'evidence summary too large; no truncated acceptance')
    return raw

def checksum_record(text, name, approved_md5):
    need(re.fullmatch(r'india-[0-9]{6}\.osm\.pbf',name)
         and re.fullmatch(r'[0-9a-f]{32}',approved_md5), 'unreviewed source pin')
    need(re.fullmatch(re.escape(approved_md5)+r' [ *]'+re.escape(name)+r'\r?\n?',text),
         'provider checksum mismatch')
    return approved_md5
