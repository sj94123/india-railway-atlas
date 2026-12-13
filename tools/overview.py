"""Build a compact nationwide overview from already validated spatial tiles."""
import json, pathlib, math
root=pathlib.Path("data")
manifest=json.loads((root/"manifest.json").read_text())
# This legacy builder deduplicates by way ID and projects tags. Never overwrite
# a versioned topology overview; use tools/topology_snapshot.py for v2.
if manifest.get("topologySchemaVersion", 1) != 1:
    raise SystemExit("Legacy overview builder refuses non-legacy topology; use tools/topology_snapshot.py")
seen=set()
out=[]
def simplify(p,tol=.004):
    if len(p)<3:return p
    a,b=p[0],p[-1]
    dx,dy=b[0]-a[0],b[1]-a[1]
    den=dx*dx+dy*dy
    best,i=0,0
    for k,q in enumerate(p[1:-1],1):
        u=max(0,min(1,((q[0]-a[0])*dx+(q[1]-a[1])*dy)/den)) if den else 0
        d=(q[0]-a[0]-u*dx)**2+(q[1]-a[1]-u*dy)**2
        if d>best:best,i=d,k
    if best<=tol*tol:return [a,b]
    return simplify(p[:i+1],tol)[:-1]+simplify(p[i:],tol)
for key in manifest["cells"]:
    for f in json.loads((root/(key+".json")).read_text()):
        if f["id"] in seen:continue
        seen.add(f["id"])
        t=f.get("tags",{})
        if t.get("railway") not in ("rail","narrow_gauge","construction","proposed") and not (t.get("construction:railway") or t.get("proposed:railway")):continue
        p=[[round(q["lat"],4),round(q["lon"],4)] for q in f["geometry"]]
        if len(p)<2:continue
        out.append({"geometry":simplify(p),"tags":{k:t[k] for k in ("railway","tracks","gauge","electrified","construction:railway","proposed:railway") if k in t}})
assert len(out)>10000
target=root/"overview.json"
target.write_text(json.dumps(out,separators=(",",":")))
print("Overview:",len(out),"features;",target.stat().st_size,"bytes")
assert target.stat().st_size<15000000
