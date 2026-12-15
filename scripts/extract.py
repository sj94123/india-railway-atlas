import re
"""Extract OSM railway ways and stations into static, spatially partitioned JSON."""
import osmium, json, math, pathlib, collections, datetime, sys, argparse, copy, hashlib
parser=argparse.ArgumentParser()
parser.add_argument("input")
parser.add_argument("--topology-v2", action="store_true")
parser.add_argument("--output", type=pathlib.Path)
parser.add_argument("--fixture", action="store_true", help="Allow small isolated prototype fixtures only")
parser.add_argument("--baseline", type=pathlib.Path, help="Read-only pinned legacy snapshot directory")
parser.add_argument("--baseline-commit", help="Exact Git commit of baseline")
args=parser.parse_args()
if args.topology_v2:
    sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]/"tools"))
    from topology_snapshot import retained_changes, station_index
def digest(path):
    with open(path,"rb") as f:
        return hashlib.file_digest(f,"sha256").hexdigest()
if args.topology_v2 and not args.fixture and args.baseline is None:
    parser.error("nonfixture prototype requires pinned legacy baseline")
if bool(args.baseline) != bool(args.baseline_commit):
    parser.error("baseline and baseline commit must be supplied together")
if args.baseline and (not args.topology_v2 or len(args.baseline_commit)!=40 or any(c not in "0123456789abcdef" for c in args.baseline_commit)):
    parser.error("baseline requires v2 and exact lowercase Git SHA")
baseline_evidence=None
if args.baseline:
    baseline_manifest=args.baseline/"manifest.json"
    baseline_stations=args.baseline/"stations.json"
    bm=json.loads(baseline_manifest.read_text())
    if bm.get("topologySchemaVersion") not in (None,1) or bm.get("prototype") or bm.get("fixture"):
        parser.error("baseline must be legacy nonprototype snapshot")
    baseline_evidence={"commit":args.baseline_commit,"manifestSha256":digest(baseline_manifest),"stationsSha256":digest(baseline_stations)}

# Prototype output is never written into the committed legacy snapshot.
if args.topology_v2:
    if args.output is None or args.output.resolve().is_relative_to(pathlib.Path("data").resolve()):
        parser.error("v2 prototype requires an isolated --output outside data/")
    out=args.output
    if out.exists() and (not out.is_dir() or any(out.iterdir())):
        parser.error("v2 prototype output must be empty")
else:
    if args.output is not None or args.fixture:
        parser.error("isolated output and fixture mode require --topology-v2")
    out=pathlib.Path("data")
out.mkdir(parents=True,exist_ok=True)
tiles=collections.defaultdict(list)
stations=[]
station_sources=collections.Counter()
invalid_stations=collections.Counter()
source_station_candidates={}
rejected_station_ids={}
old_stations_path=(args.baseline or out)/'stations.json'
previous_stations=json.loads(old_stations_path.read_text()) if old_stations_path.exists() else []
counts=collections.Counter()
topology_audit=collections.Counter()
way_audit={}
excluded_way_ids={}

def restriction_tags(t):
    return {k:v for k,v in dict(t).items() if re.search('^(?:access|oneway|direction|train|rail|railway:(?:access|direction|preferred_direction|bidirectional|oneway)|vehicle|motor_vehicle|foot|bicycle|horse|motorcar|motorcycle|bus|psv|hgv|goods|taxi|tram|light_rail|subway|freight|passenger)(?::|$)',k) or re.search('(?:^|:)(?:conditional|forward|backward)$',k)}

def tags(t):
    keys=("name","ref","railway:ref","railway","tracks","gauge","electrified","voltage","frequency","maxspeed","service","construction","proposed","construction:railway","proposed:railway","usage","station","public_transport","network","operator","name:en","railway:station_category")
    if args.topology_v2:
        keys+=("bridge","tunnel","layer","disused","abandoned","disused:railway","abandoned:railway")
    result = {k:t[k] for k in keys if k in t}
    if args.topology_v2:result.update(restriction_tags(t))
    return result

def v2_exclusion(t):
    """Broad acquisition is not eligibility. Preserve raw lifecycle tags on eligible rail.
    A typed inactive rail remains evidence, not proof of current operation.
    Untyped or conflicting lifecycle claims are quarantined rather than guessed.
    """
    kind=t.get("railway")
    states=("construction","proposed","disused","abandoned")
    rail=("rail","narrow_gauge")
    flags=[s+":railway" for s in states if t.get(s+":railway")]
    # Delimit fields without rewriting the source railway tag itself.
    category="|".join([kind or "lifecycle", *flags])
    if kind in ("station","halt"):
        return "station-area:"+category
    if kind not in rail+states and not flags:
        return "outside-policy:"+(kind or "untagged")
    if t.get("service") in ("siding","spur","yard"):
        return "service:"+t.get("service")+":"+category
    values=[t.get(k) for k in flags]
    if kind in states and t.get(kind):
        values.append(t.get(kind))
    if kind is not None and kind not in rail+states:
        return "nonrail-direct:"+category
    if any(value in ("platform","subway","tram","light_rail","monorail","ferry",
                     "train_ferry","funicular","miniature","preserved","station","halt")
           for value in values):
        return "nonrail-lifecycle:"+category
    # A boolean or unspecified namespace is not evidence of track type.
    if any(value not in rail and value not in ("yes","no") for value in values):
        return "unresolved-lifecycle:"+category
    typed={value for value in values if value in rail}
    if kind in rail:
        typed.add(kind)
    if len(typed)>1:
        return "conflicting-rail-type:"+category
    if not typed:
        return "unresolved-lifecycle:"+category
    if any(t.get(k) not in rail for k in flags):
        return "unresolved-lifecycle:"+category
    return None

def vertex_runs(nodes, invalid_indices):
    """Keep original indices; invalid locations terminate a run, never bridge a gap."""
    run=[]
    previous_valid=False
    for i,n in enumerate(nodes):
        valid=n.location.valid() and n.ref>0
        if valid:
            lat,lon=n.location.lat,n.location.lon
            valid=math.isfinite(lat) and math.isfinite(lon) and -90<=lat<=90 and -180<=lon<=180
        if i and not (valid and previous_valid):
            topology_audit["dropped_edges"]+=1
        previous_valid=valid
        if not valid:
            topology_audit["invalid_vertices"]+=1
            invalid_indices.append(i)
            if len(run)>=2:yield run
            elif run:topology_audit["singleton_runs"]+=1
            run=[]
            continue
        run.append({"lat":round(lat,6),"lon":round(lon,6),"nodeId":str(n.ref),"vertexIndex":i})
    if len(run)>=2:yield run
    elif run:topology_audit["singleton_runs"]+=1
class Rails(osmium.SimpleHandler):
    def station_candidate(self,obj,kind):
        if args.topology_v2:
            key=str(obj.id) if kind=="node" else f"osm-{kind}-{obj.id}"
            if key in source_station_candidates:raise ValueError("Duplicate source station candidate")
            source_station_candidates[key]=kind
    def relation(self,r):
        if r.tags.get("railway") in ("station","halt"):
            self.station_candidate(r,"relation")
    def node(self,n):
        if n.tags.get("railway") in ("station","halt"):
            self.station_candidate(n,"node")
            if not n.location.valid():
                if args.topology_v2:rejected_station_ids[str(n.id)]="invalid-node-location"
                invalid_stations["node"]+=1
                return
            station_sources["node"]+=1
            stations.append({"id":n.id,"lat":round(n.location.lat,6),"lon":round(n.location.lon,6),"tags":tags(n.tags),"osm_type":"node"})
    def way(self,w):
        t=w.tags
        if t.get("railway") in ("station","halt"):
            self.station_candidate(w,"way")
        if args.topology_v2:
            reason=v2_exclusion(t)
            if reason is not None:
                excluded_way_ids[str(w.id)]=reason
                return
        else:
            if t.get("railway") in ("station","halt"):return
            lifecycle=("construction:railway","proposed:railway")
            if t.get("railway") not in ("rail","narrow_gauge","construction","proposed","disused","abandoned") and not any(t.get(k) for k in lifecycle):return
            if t.get("service") in ("siding","spur","yard","crossover"):return
        if args.topology_v2:
            before=topology_audit["invalid_vertices"]
            invalid=[]
            runs=list(vertex_runs(w.nodes,invalid))
            way_audit[str(w.id)]={"vertices":len(w.nodes),"invalid":invalid,"runs":[[g[0]["vertexIndex"],len(g)] for g in runs]}
            topology_audit["source_ways"]+=1
            if topology_audit["invalid_vertices"]>before:topology_audit["affected_ways"]+=1
            if not runs:topology_audit["ways_without_runs"]+=1
            for g in runs:
                f={"id":w.id,"run":g[0]["vertexIndex"],"type":"way","tags":tags(t),"geometry":g}
                for y in range(math.floor(min(p["lat"] for p in g)),math.floor(max(p["lat"] for p in g))+1):
                    for x in range(math.floor(min(p["lon"] for p in g)),math.floor(max(p["lon"] for p in g))+1):
                        tiles[f"{y}_{x}"].append(f)
                counts[t.get("railway","lifecycle")]+=1
                topology_audit["emitted_runs"]+=1
            return
        p=[(round(n.lat,6),round(n.lon,6)) for n in w.nodes if n.location.valid()]
        if len(p)<2:return
        f={"id":w.id,"type":"way","tags":tags(t),"geometry":[{"lat":a,"lon":b} for a,b in p]}
        # Index every grid cell crossed by the bounding box (deduplicated in browser).
        for y in range(math.floor(min(a for a,b in p)),math.floor(max(a for a,b in p))+1):
            for x in range(math.floor(min(b for a,b in p)),math.floor(max(b for a,b in p))+1):
                tiles[f"{y}_{x}"].append(f)
        counts[t.get("railway","lifecycle")]+=1
    def area(self,a):
        if a.tags.get("railway") not in ("station","halt"):return
        kind="way" if a.from_way() else "relation"
        rings=[]
        for ring in a.outer_rings():
            p=[(n.lat,n.lon) for n in ring if n.location.valid()]
            if len(p)>1 and p[0]==p[-1]:p.pop()
            if p:rings.append(p)
        if not rings:
            if args.topology_v2:rejected_station_ids[f"osm-{kind}-{a.orig_id()}"]="invalid-area-location"
            invalid_stations[kind]+=1
            return
        p=max(rings,key=len)
        station_sources[kind]+=1
        stations.append({"id":"osm-"+kind+"-"+str(a.orig_id()),"lat":round(sum(y for y,x in p)/len(p),6),"lon":round(sum(x for y,x in p)/len(p),6),"tags":tags(a.tags),"osm_type":kind})
Rails().apply_file(str(args.input),locations=True,idx="flex_mem")
def write(path,obj):
    path.write_text(json.dumps(obj,separators=(",",":"),ensure_ascii=False),encoding="utf-8")
if not args.fixture and ((topology_audit["source_ways"] if args.topology_v2 else sum(counts.values()))<10000 or len(stations)<1000):raise SystemExit("Incomplete extract: refuse to publish")
for key,features in tiles.items():write(out/(key+".json"),features)
# Merge only close representations of the same coded station; keep distant conflicts.
dedup=[]
by_code=collections.defaultdict(list)
recovered=[]
duplicates=[]
raw_records={str(s["id"]):copy.deepcopy(s) for s in stations} if args.topology_v2 else {}
def code(s):
    return (s["tags"].get("railway:ref") or s["tags"].get("ref") or "").strip().upper()
def metro(s):
    return s["tags"].get("station") in ("subway","light_rail","monorail") or s["tags"].get("railway")=="subway"
for s in sorted(stations,key=lambda s:(not bool(code(s)),s.get("osm_type")!="node")):
    c=code(s)
    matches=[q for q in by_code.get(c, ()) if c and metro(s)==metro(q) and abs(s["lat"]-q["lat"])<.005 and abs(s["lon"]-q["lon"])<.005]
    if matches:
        q=matches[0]
        evidence={"kept":q["id"],"removed":s["id"],"code":c}
        if args.topology_v2:
            evidence.update(kept_raw=raw_records[str(q["id"])],removed_raw=raw_records[str(s["id"])],
                kept_before_merge=copy.deepcopy(q),
                conflicting_tags={k:{"kept":q["tags"][k],"removed":v} for k,v in s["tags"].items() if k in q["tags"] and q["tags"][k]!=v})
        for k,v in s["tags"].items():q["tags"].setdefault(k,v)
        duplicates.append(evidence)
        continue
    dedup.append(s)
    if c:by_code[c].append(s)
    if s.get("osm_type") in ("way","relation"):recovered.append(s)
stations=dedup
if args.topology_v2 and not args.fixture and len(stations)<1000:
    raise SystemExit("Incomplete final station extract")
old_codes={code(s) for s in previous_stations if code(s)}
new_codes={c for c in by_code if c}-old_codes
audit={"generated":datetime.datetime.now(datetime.timezone.utc).isoformat(),"previous_records":len(previous_stations),"raw_station_sources":dict(station_sources),"invalid_locations":dict(invalid_stations),"final_records":len(stations),"recovered_area_stations":recovered,"new_codes":sorted(new_codes),"missing_codes":[s for s in stations if not code(s)],"missing_names":[s for s in stations if not s["tags"].get("name")],"duplicate_representations_removed":duplicates,"ambiguous_codes":{c:v for c,v in by_code.items() if len(v)>1}}
if args.topology_v2:
    if len(raw_records) != sum(station_sources.values()):
        raise SystemExit("Duplicate raw station identity")
    audit["rawRecords"]=list(raw_records.values())
    # No emitted area may mean a non-area way, unsupported relation, or failed
    # assembly. This is explicit unresolved evidence, not a proven cause.
    for key,kind in source_station_candidates.items():
        if key not in raw_records and key not in rejected_station_ids:
            if kind=="node":raise ValueError("Unaccounted station node")
            rejected_station_ids[key]="no-emitted-area"
    if set(source_station_candidates) != set(raw_records)|set(rejected_station_ids) or set(raw_records)&set(rejected_station_ids):
        raise ValueError("Source station accounting mismatch")
    audit["sourceStationCandidates"]=source_station_candidates
    audit["rejectedStationIds"]=rejected_station_ids
    if args.baseline:
        if len(previous_stations)!=bm["stations"]:
            raise SystemExit("Baseline station count mismatch")
        previous_ids={str(s["id"]) for s in previous_stations}
        final_ids={str(s["id"]) for s in stations}
        audit["baselineCoverage"]={"baseline":baseline_evidence,
            "missingRaw":sorted(previous_ids-set(raw_records)),
            "missingFinal":sorted(previous_ids-final_ids),
            "addedFinal":sorted(final_ids-previous_ids)}
        changes=retained_changes(station_index(previous_stations),station_index(stations))
        audit["baselineCoverage"].update(retainedFinalChanges=changes,
            reviewRequiredIds=[c["id"] for c in changes if c["review"]])
    write(out/"way-audit.json",way_audit)
write(out/"station-audit.json",audit)
write(out/"stations.json",stations)
print("Station audit:",json.dumps({k:v for k,v in audit.items() if k in ("previous_records","raw_station_sources","invalid_locations","final_records")}),"Area records retained:",len(recovered),"Ambiguous codes:",len(audit["ambiguous_codes"]))
manifest={"source":"Geofabrik India OpenStreetMap extract","license":"ODbL-1.0","generated":datetime.datetime.now(datetime.timezone.utc).isoformat(),"cells":sorted(tiles),"stations":len(stations),"ways":dict(counts)}
if args.topology_v2:
    manifest.update(restrictionEvidenceVersion=1,topologySchemaVersion=2,topologyAudit=dict(topology_audit),prototype=True,fixture=args.fixture)
    manifest["railEligibility"]={"version":2,"excludedWayIds":excluded_way_ids,
        "excludedCategories":dict(collections.Counter(excluded_way_ids.values()))}
    manifest["inputEvidence"]={"filteredInputSha256":digest(args.input),"filteredInputBytes":pathlib.Path(args.input).stat().st_size}
    if baseline_evidence:manifest["baseline"]=baseline_evidence
    if args.fixture:manifest["source"]="Synthetic test fixture (not railway data)"
write(out/"manifest.json",manifest)
print("Rail ways:",sum(counts.values()),"Stations:",len(stations),"Cells:",len(tiles))
