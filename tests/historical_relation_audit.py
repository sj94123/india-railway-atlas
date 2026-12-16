"""One approved historical relation body diagnostic. No ownership or traversal claims."""
import json, re, subprocess, tempfile, pathlib
version=subprocess.run(["curl","-q","--version"],capture_output=True,text=True,check=True).stdout
m=re.match(r"curl (\d+)\.(\d+)\.(\d+)",version)
assert m and tuple(map(int,m.groups())) >= (8,4,0), "curl cannot enforce streaming body cap"
query='[out:json][timeout:10][maxsize:8000000][date:"2026-12-13T21:20:59Z"];rel(11137260)(if:version()==72);out body 1;'
with tempfile.TemporaryDirectory() as d:
    out=pathlib.Path(d)/"response.json"
    p=subprocess.run(["curl","-q","--proto","=https","--retry","0","--max-redirs","0","--max-time","20","--max-filesize","1048576","--header","Accept-Encoding: identity","--silent","--show-error","--get","--data-urlencode","data="+query,"--output",str(out),"--write-out","%{http_code}","https://overpass.private.coffee/api/interpreter"],capture_output=True,text=True,timeout=25)
    assert p.returncode==0 and p.stdout=="200", f"historical request refused: curl={p.returncode} HTTP={p.stdout}"
    assert 0<out.stat().st_size<=1048576
    x=json.loads(out.read_bytes())
assert not x.get("remark") and len(x.get("elements",[]))==1
r=x["elements"][0]
assert r["type"]=="relation" and r["id"]==11137260
assert not any(k in r for k in ("user","uid","changeset","timestamp")), "unexpected editor metadata"
assert r["tags"].get("ref")=="12952" and r["tags"].get("operator")=="Western Railway"
assert r["tags"].get("route")=="train"
members=r["members"]; assert len(members)==641
for idx,ref in ((5,7553582411),(7,7553684169)):
    assert members[idx]["type"]=="node" and members[idx]["ref"]==ref and members[idx]["role"]=="stop"
hits={str(w):[{"index":i,"role":v.get("role","")} for i,v in enumerate(members) if v["type"]=="way" and v["ref"]==w] for w in (807749572,207567247)}
print("HISTORICAL_RELATION_DIAGNOSTIC",json.dumps({"relation":11137260,"versionFilter":72,"date":"2026-12-13T21:20:59Z","memberCount":len(members),"ref":"12952","operator":"Western Railway","stops":[5,7],"incidentWayMembership":hits,"continuousTraversalVerified":False},separators=(",",":")))
