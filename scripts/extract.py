"""Extract OSM railway ways and stations into static, spatially partitioned JSON."""
import osmium, json, math, pathlib, collections, datetime, sys
out=pathlib.Path("data")
out.mkdir(exist_ok=True)
tiles=collections.defaultdict(list)
stations=[]
station_sources=collections.Counter()
invalid_stations=collections.Counter()
old_stations_path=out/'stations.json'
previous_stations=json.loads(old_stations_path.read_text()) if old_stations_path.exists() else []
counts=collections.Counter()
def tags(t):
    return {k:t[k] for k in ("name","ref","railway:ref","railway","tracks","gauge","electrified","voltage","frequency","maxspeed","service","construction","proposed","construction:railway","proposed:railway","usage","station","public_transport","network","operator","name:en","railway:station_category") if k in t}
class Rails(osmium.SimpleHandler):
    def node(self,n):
        if n.tags.get("railway") in ("station","halt"):
            if not n.location.valid():
                invalid_stations["node"]+=1
                return
            station_sources["node"]+=1
            stations.append({"id":n.id,"lat":round(n.location.lat,6),"lon":round(n.location.lon,6),"tags":tags(n.tags),"osm_type":"node"})
    def way(self,w):
        t=w.tags
        if t.get("railway") in ("station","halt"):return
        if t.get("railway") not in ("rail","narrow_gauge","construction","proposed","disused","abandoned") and not (t.get("construction:railway") or t.get("proposed:railway")):return
        if t.get("service") in ("siding","spur","yard","crossover"):return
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
            invalid_stations[kind]+=1
            return
        p=max(rings,key=len)
        station_sources[kind]+=1
        stations.append({"id":"osm-"+kind+"-"+str(a.orig_id()),"lat":round(sum(y for y,x in p)/len(p),6),"lon":round(sum(x for y,x in p)/len(p),6),"tags":tags(a.tags),"osm_type":kind})
Rails().apply_file(sys.argv[1],locations=True,idx="flex_mem")
def write(path,obj):
    path.write_text(json.dumps(obj,separators=(",",":"),ensure_ascii=False),encoding="utf-8")
if sum(counts.values())<10000 or len(stations)<1000:raise SystemExit("Incomplete extract: refuse to publish")
for key,features in tiles.items():write(out/(key+".json"),features)
# Merge only close representations of the same coded station; keep distant conflicts.
dedup=[]
by_code=collections.defaultdict(list)
recovered=[]
duplicates=[]
def code(s):
    return (s["tags"].get("railway:ref") or s["tags"].get("ref") or "").strip().upper()
def metro(s):
    return s["tags"].get("station") in ("subway","light_rail","monorail") or s["tags"].get("railway")=="subway"
for s in sorted(stations,key=lambda s:(not bool(code(s)),s.get("osm_type")!="node")):
    c=code(s)
    matches=[q for q in by_code[c] if c and metro(s)==metro(q) and abs(s["lat"]-q["lat"])<.005 and abs(s["lon"]-q["lon"])<.005]
    if matches:
        q=matches[0]
        for k,v in s["tags"].items():q["tags"].setdefault(k,v)
        duplicates.append({"kept":q["id"],"removed":s["id"],"code":c})
        continue
    dedup.append(s)
    if c:by_code[c].append(s)
    if s.get("osm_type") in ("way","relation"):recovered.append(s)
stations=dedup
old_codes={code(s) for s in previous_stations if code(s)}
new_codes=set(by_code)-old_codes
audit={"generated":datetime.datetime.now(datetime.timezone.utc).isoformat(),"previous_records":len(previous_stations),"raw_station_sources":dict(station_sources),"invalid_locations":dict(invalid_stations),"final_records":len(stations),"recovered_area_stations":recovered,"new_codes":sorted(new_codes),"missing_codes":[s for s in stations if not code(s)],"missing_names":[s for s in stations if not s["tags"].get("name")],"duplicate_representations_removed":duplicates,"ambiguous_codes":{c:v for c,v in by_code.items() if len(v)>1}}
write(out/"station-audit.json",audit)
write(out/"stations.json",stations)
print("Station audit:",json.dumps({k:v for k,v in audit.items() if k in ("previous_records","raw_station_sources","invalid_locations","final_records")}),"Area records retained:",len(recovered),"Ambiguous codes:",len(audit["ambiguous_codes"]))
write(out/"manifest.json",{"source":"Geofabrik India OpenStreetMap extract","license":"ODbL-1.0","generated":datetime.datetime.now(datetime.timezone.utc).isoformat(),"cells":sorted(tiles),"stations":len(stations),"ways":dict(counts)})
print("Rail ways:",sum(counts.values()),"Stations:",len(stations),"Cells:",len(tiles))
