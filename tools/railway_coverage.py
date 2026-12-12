"""Compare mapped railway coverage with an exact legacy Git snapshot.

Diagnostic only: way IDs may change upstream, midpoint regions are approximate,
and mapped centreline length is not official railway mileage or track-km.
"""
import argparse
import collections
import hashlib
import json
import math
import pathlib
import re
import subprocess

from topology_snapshot import CELL, read, require, number

PINNED_BASELINE = "7a6e8504d40702ac2afa7b52cb787f3681dac608"


def git(repo, *args):
    return subprocess.check_output(["git", "-C", str(repo), *args])


def pinned_files(repo, commit):
    require(re.fullmatch(r"[0-9a-f]{40}", commit), "exact baseline Git SHA required")
    require(git(repo, "rev-parse", commit + "^{commit}").decode().strip() == commit,
            "baseline revision mismatch")
    entries = {}
    for entry in git(repo, "ls-tree", "-z", commit, "data/").split(b"\0"):
        if not entry:
            continue
        meta, name = entry.decode().split("\t", 1)
        mode, kind, sha = meta.split()
        if name == "data/manifest.json" or CELL.fullmatch(pathlib.PurePosixPath(name).stem):
            require(mode == "100644" and kind == "blob" and name.endswith(".json"),
                    "unexpected baseline file type")
            entries[pathlib.PurePosixPath(name).name] = sha
    require("manifest.json" in entries, "baseline manifest absent from revision")
    return entries


def verified_bytes(path, expected):
    data = path.read_bytes()
    blob = hashlib.sha1(b"blob " + str(len(data)).encode() + b"\0" + data).hexdigest()
    require(blob == expected, f"baseline Git blob mismatch: {path.name}")
    return hashlib.sha256(data).hexdigest()


def classification(tags):
    # Preserve raw distinctions, including contradictory lifecycle assertions.
    lifecycle = [k + "=" + tags[k] for k in
                 ("construction:railway", "proposed:railway", "disused:railway", "abandoned:railway")
                 if tags.get(k)]
    return "|".join([tags.get("railway") or "unknown", *lifecycle,
                     "service=" + (tags.get("service") or "unspecified"),
                     "gauge=" + (tags.get("gauge") or "unspecified"),
                     "tracks=" + (tags.get("tracks") or "unspecified"),
                     "usage=" + (tags.get("usage") or "unspecified")])


def metres(a, b):
    lat1, lat2 = math.radians(a[0]), math.radians(b[0])
    dlat, dlon = lat2-lat1, math.radians(b[1]-a[1])
    h = math.sin(dlat/2)**2 + math.cos(lat1)*math.cos(lat2)*math.sin(dlon/2)**2
    return 6371000 * 2 * math.asin(math.sqrt(min(1, max(0, h))))


def load(root, *, pinned=None, v2=False):
    root = pathlib.Path(root)
    hashes = {}
    if pinned is not None:
        hashes["manifest.json"] = verified_bytes(root/"manifest.json", pinned["manifest.json"])
    manifest = read(root/"manifest.json")
    require((manifest.get("topologySchemaVersion") == 2) if v2 else
            (manifest.get("topologySchemaVersion") in (None, 1) and not manifest.get("prototype")
             and not manifest.get("fixture")), "wrong snapshot schema")
    cells = manifest["cells"]
    require(isinstance(cells, list) and len(cells) == len(set(cells))
            and all(CELL.fullmatch(cell) for cell in cells), "invalid manifest cells")
    names = {cell+".json" for cell in cells}
    actual = {p.name for p in root.glob("*.json") if CELL.fullmatch(p.stem)}
    require(actual == names, "unexpected or missing tile files")
    if pinned is not None:
        require(set(pinned) == names | {"manifest.json"}, "baseline manifest/tree tile mismatch")
    seen = {}
    ways = {}
    totals = collections.defaultdict(float)
    for cell in sorted(cells):
        name = cell+".json"
        path = root/name
        if pinned is not None:
            hashes[name] = verified_bytes(path, pinned[name])
        rows = read(path)
        require(isinstance(rows,list), "invalid tile")
        local = set()
        for row in rows:
            wid = row.get("id")
            run = row.get("run") if v2 else 0
            require(type(wid) is int and wid > 0 and type(run) is int and run >= 0,
                    "invalid way/run identity")
            key = (wid,run)
            require(key not in local, "duplicate run within tile")
            local.add(key)
            # Keep a compact content fingerprint, not a second geometry graph.
            fingerprint = hashlib.sha256(json.dumps(row,sort_keys=True,separators=(",",":"),
                                                     allow_nan=False).encode()).hexdigest()
            if key in seen:
                require(seen[key] == fingerprint, "conflicting cross-tile way copies")
                continue
            seen[key] = fingerprint
            tags = row["tags"]
            require(isinstance(tags,dict) and all(isinstance(k,str) and isinstance(v,str)
                                                  for k,v in tags.items()), "invalid way tags")
            cls = classification(tags)
            points = row["geometry"]
            require(len(points) >= 2 and all(number(p.get("lat"),90) and number(p.get("lon"),180)
                                             for p in points), "invalid way geometry")
            if v2:
                require(all(p.get("vertexIndex") == run+i for i,p in enumerate(points)),
                        "nonconsecutive candidate run")
            coords = [(p["lat"],p["lon"]) for p in points]
            way = ways.setdefault(wid, {"class":cls,"metres":0.0,"runs":0,"geometry":[],
                                       "policyHints":[]})
            require(way["class"] == cls, "inconsistent way classification")
            if tags.get("service") == "crossover":
                way["policyHints"] = sorted(set(way["policyHints"]) | {"crossover-retained-in-v2"})
            if tags.get("disused:railway") or tags.get("abandoned:railway"):
                way["policyHints"] = sorted(set(way["policyHints"]) | {"lifecycle-filter-expanded"})
            way["runs"] += 1
            way["geometry"].append((run,hashlib.sha256(json.dumps(coords,separators=(",",":")).encode()).hexdigest()))
            for a,b in zip(coords,coords[1:]):
                length = metres(a,b)
                way["metres"] += length
                # Edge midpoint attribution avoids double-counting bounding-box tile copies.
                region = f"{math.floor((a[0]+b[0])/2)}_{math.floor((a[1]+b[1])/2)}"
                totals[(region,cls)] += length
    for way in ways.values():
        way["geometry"].sort()
    return ways, totals, hashes


def compare(baseline, candidate, *, repo, commit):
    old, a, hashes = load(baseline,pinned=pinned_files(repo,commit))
    new, b, _ = load(candidate,v2=True)
    audit = read(pathlib.Path(candidate)/"way-audit.json")
    require(isinstance(audit,dict) and all(re.fullmatch(r"[1-9][0-9]*", k) for k in audit),
            "invalid candidate way audit IDs")
    zero = {int(k) for k,v in audit.items() if not v["runs"]}
    require(set(map(int,audit)) == set(new) | zero and not (set(new) & zero),
            "candidate audit/geometry ID mismatch")
    missing = sorted(set(old)-set(new))
    added = sorted(set(new)-set(old))
    changed = []
    for wid in sorted(set(old)&set(new)):
        before,after = old[wid],new[wid]
        if before["class"] != after["class"] or before["geometry"] != after["geometry"]:
            changed.append({"id":wid,"beforeClass":before["class"],"afterClass":after["class"],
                            "beforeMetres":round(before["metres"],3),"afterMetres":round(after["metres"],3),
                            "beforeRuns":before["runs"],"afterRuns":after["runs"]})
    return {"baselineCommit":commit,"baselineSha256":hashes,
            "baselineWayCount":len(old),"candidateMappedWayCount":len(new),
            "candidateZeroRunIds":sorted(zero),
            "missing":[{"id":wid,"class":old[wid]["class"],"metres":round(old[wid]["metres"],3),
                        "review":"candidate-zero-run" if wid in zero else "unexplained-absence"} for wid in missing],
            "added":[{"id":wid,"class":new[wid]["class"],"metres":round(new[wid]["metres"],3),
                      "possiblePolicyExplanations":new[wid]["policyHints"]} for wid in added],
            "changed":changed,
            "regionalMappedLength":[{"region":r,"class":c,"beforeMetres":round(a.get((r,c),0),3),
                                     "afterMetres":round(b.get((r,c),0),3),
                                     "deltaMetres":round(b.get((r,c),0)-a.get((r,c),0),3)}
                                    for r,c in sorted(a.keys()|b.keys())],
            "limitations":"Mapped centreline length, not official mileage or track-km. One-degree edge midpoint bins; long edges are not clipped. ID changes may reflect upstream splits/merges. Policy hints are not proof of legitimate change; review required. Run after source reconciliation."}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--baseline",type=pathlib.Path,required=True)
    p.add_argument("--baseline-commit",default=PINNED_BASELINE)
    p.add_argument("--repo",type=pathlib.Path,default=pathlib.Path("."))
    p.add_argument("--candidate",type=pathlib.Path)
    p.add_argument("--report",type=pathlib.Path)
    args=p.parse_args()
    if args.candidate is None:
        ways,totals,hashes=load(args.baseline,pinned=pinned_files(args.repo,args.baseline_commit))
        print(json.dumps({"baselineCommit":args.baseline_commit,"ways":len(ways),
                          "hashedFiles":len(hashes),"mappedMetres":round(sum(totals.values()),3)}))
        return
    require(args.report is not None,"candidate comparison requires report")
    result=compare(args.baseline,args.candidate,repo=args.repo,commit=args.baseline_commit)
    with args.report.open("x",encoding="utf-8") as f:
        json.dump(result,f,sort_keys=True,separators=(",",":"))
    print(json.dumps({"missing":len(result["missing"]),"added":len(result["added"]),
                      "changed":len(result["changed"]),"report":str(args.report)}))


if __name__ == "__main__":
    main()
