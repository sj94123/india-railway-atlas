"""Extract OSM railway ways and stations into static, spatially partitioned JSON."""
import osmium, json, math, pathlib, collections, datetime, sys
out=pathlib.Path("data")
out.mkdir(exist_ok=True)
tiles=collections.defaultdict(list)
stations=[]
counts=collections.Counter()
def tags(t):
    return {k:t[k] for k in ("name","ref","railway:ref","railway","tracks","gauge","electrified","voltage","frequency","maxspeed","service","construction","proposed","construction:railway","proposed:railway","usage") if k in t}
class Rails(osmium.SimpleHandler):
    def node(self,n):
        if n.tags.get("railway") in ("station","halt") and n.location.valid():
            stations.append({"id":n.id,"lat":round(n.location.lat,6),"lon":round(n.location.lon,6),"tags":tags(n.tags)})
    def way(self,w):
        t=w.tags
        if t.get("railway") in ("station","halt"):
            p=[(n.lat,n.lon) for n in w.nodes if n.location.valid()]
            if len(p)>1:
                if p[0]==p[-1]:p.pop()
                if p:
                    stations.append({"id":"osm-way-"+str(w.id),"lat":round(sum(a for a,b in p)/len(p),6),"lon":round(sum(b for a,b in p)/len(p),6),"tags":tags(t)})
            return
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
Rails().apply_file(sys.argv[1],locations=True,idx="flex_mem")
def write(path,obj):
    path.write_text(json.dumps(obj,separators=(",",":"),ensure_ascii=False),encoding="utf-8")
if sum(counts.values())<10000 or len(stations)<1000:raise SystemExit("Incomplete extract: refuse to publish")
for key,features in tiles.items():write(out/(key+".json"),features)
# Prefer coded node records when a nearby area represents the same station.
dedup=[]
by_code=collections.defaultdict(list)
for s in sorted(stations,key=lambda s:isinstance(s["id"],str)):
    c=s["tags"].get("railway:ref") or s["tags"].get("ref")
    if c and any(abs(s["lat"]-q["lat"])<.005 and abs(s["lon"]-q["lon"])<.005 for q in by_code[c]):continue
    dedup.append(s)
    if c:by_code[c].append(s)
stations=dedup
write(out/"stations.json",stations)
write(out/"manifest.json",{"source":"Geofabrik India OpenStreetMap extract","license":"ODbL-1.0","generated":datetime.datetime.now(datetime.timezone.utc).isoformat(),"cells":sorted(tiles),"stations":len(stations),"ways":dict(counts)})
print("Rail ways:",sum(counts.values()),"Stations:",len(stations),"Cells:",len(tiles))
