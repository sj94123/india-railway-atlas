"""Isolated v2 snapshot checks. Not a production promotion mechanism."""
import argparse
import collections
import json
import math
import pathlib
import re

CELL = re.compile(r"-?(?:0|[1-9][0-9]*)_-?(?:0|[1-9][0-9]*)")
NODE = re.compile(r"[1-9][0-9]*")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def read(path):
    def pairs(items):
        result = {}
        for key, value in items:
            require(key not in result, f"duplicate JSON key {key}")
            result[key] = value
        return result
    return json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=pairs)


def number(value, bound):
    return type(value) in (int, float) and math.isfinite(value) and abs(value) <= bound


def validate(root, *, allow_prototype=False, allow_fixture=False, check_overview=True):
    root = pathlib.Path(root)
    manifest = read(root / "manifest.json")
    require(manifest.get("topologySchemaVersion") == 2, "expected v2 manifest")
    require(type(manifest.get("prototype")) is bool and type(manifest.get("fixture")) is bool,
            "explicit prototype and fixture flags required")
    require(allow_prototype and manifest["prototype"], "v2 promotion not implemented; isolated prototype only")
    require(not manifest["fixture"] or allow_fixture, "fixture rejected")
    require(manifest.get("license") == "ODbL-1.0", "unexpected license")
    cells = manifest["cells"]
    require(isinstance(cells, list) and all(isinstance(c, str) and CELL.fullmatch(c) for c in cells),
            "invalid cells")
    require(len(cells) == len(set(cells)) and bool(cells), "duplicate or empty cell list")
    actual = {p.stem for p in root.glob("*.json") if CELL.fullmatch(p.stem)}
    require(actual == set(cells), "missing or extra tile file")
    records = {}
    memberships = collections.defaultdict(set)
    nodes = {}
    way_indices = collections.defaultdict(set)
    way_tags = {}
    for cell in cells:
        rows = read(root / (cell + ".json"))
        require(isinstance(rows, list) and bool(rows), f"empty or invalid tile {cell}")
        local = set()
        for row in rows:
            wid, run = row.get("id"), row.get("run")
            require(row.get("type") == "way" and type(wid) is int and 0 < wid <= 9007199254740991
                    and type(run) is int and run >= 0, "invalid way/run ID or mixed legacy tile")
            key = (wid, run)
            require(key not in local, f"duplicate run in tile {cell}: {key}")
            local.add(key)
            require(isinstance(row.get("tags"), dict), f"invalid tags {key}")
            g = row.get("geometry")
            require(isinstance(g, list) and len(g) >= 2, f"invalid geometry {key}")
            for offset, p in enumerate(g):
                nid = p.get("nodeId")
                require(isinstance(nid, str) and NODE.fullmatch(nid), f"invalid or missing node ID {key}")
                require(type(p.get("vertexIndex")) is int and p["vertexIndex"] == run + offset,
                        f"nonadjacent original indices {key}")
                require(number(p.get("lat"), 90) and number(p.get("lon"), 180),
                        f"invalid coordinates {key}")
                coord = (p["lat"], p["lon"])
                require(nid not in nodes or nodes[nid] == coord, f"conflicting coordinates for node {nid}")
                nodes[nid] = coord
            if key in records:
                require(records[key] == row, f"conflicting tile copies {key}")
            else:
                indices = way_indices[wid]
                require(not any(i in indices for i in range(run, run + len(g))),
                        f"overlapping runs on source way {wid}")
                indices.update(range(run, run + len(g)))
                records[key] = row
            memberships[key].add(cell)
    for (wid, run), row in records.items():
        require(wid not in way_tags or way_tags[wid] == row["tags"],
                f"inconsistent source way tags {wid}")
        way_tags[wid] = row["tags"]
        require(run == 0 or run - 1 not in way_indices[wid],
                f"adjacent split runs on source way {wid}")
    # Cross-check all emitted ranges against the extractor's original-index audit.
    # This detects internal inconsistency, not an input way omitted from both files.
    way_audit = read(root / "way-audit.json")
    require(isinstance(way_audit, dict), "invalid per-way audit")
    observed = collections.defaultdict(list)
    for (wid, run), row in records.items():
        observed[str(wid)].append([run, len(row["geometry"])])
    totals = collections.Counter()
    for wid, entry in way_audit.items():
        require(NODE.fullmatch(wid) and isinstance(entry, dict), "invalid audited way")
        n, invalid = entry.get("vertices"), entry.get("invalid")
        require(type(n) is int and n >= 0 and isinstance(invalid, list)
                and all(type(i) is int and 0 <= i < n for i in invalid)
                and invalid == sorted(set(invalid)), f"invalid omitted indices {wid}")
        ranges = []
        for a, b in zip([-1] + invalid, invalid + [n]):
            if b-a > 2:
                ranges.append([a+1,b-a-1])
            elif b-a == 2:
                totals["singleton_runs"] += 1
        require(entry.get("runs") == ranges == sorted(observed.pop(wid, [])),
                f"per-way run audit mismatch {wid}")
        totals["source_ways"] += 1
        totals["invalid_vertices"] += len(invalid)
        totals["affected_ways"] += bool(invalid)
        totals["ways_without_runs"] += not ranges
        totals["emitted_runs"] += len(ranges)
        valid_edges = sum(length-1 for _, length in ranges)
        totals["dropped_edges"] += max(n-1,0)-valid_edges
    require(not observed, "missing per-way audit records")
    for name, value in totals.items():
        require(manifest["topologyAudit"].get(name,0) == value,
                f"per-way aggregate mismatch {name}")
    for key, row in records.items():
        g = row["geometry"]
        expected = {f"{y}_{x}"
                    for y in range(math.floor(min(p["lat"] for p in g)), math.floor(max(p["lat"] for p in g)) + 1)
                    for x in range(math.floor(min(p["lon"] for p in g)), math.floor(max(p["lon"] for p in g)) + 1)}
        require(memberships[key] == expected, f"incomplete or extra tile membership {key}")
    counts = collections.Counter(w["tags"].get("railway", "lifecycle") for w in records.values())
    require(dict(counts) == manifest["ways"], "run classification counts mismatch")
    audit = manifest["topologyAudit"]
    require(audit.get("emitted_runs") == len(records), "run count mismatch")
    require(audit.get("source_ways") == len(way_indices) + audit.get("ways_without_runs", 0),
            "source way count mismatch")
    stations = read(root / "stations.json")
    station_audit = read(root / "station-audit.json")
    require(isinstance(stations, list) and len(stations) == manifest["stations"] == station_audit["final_records"],
            "station count mismatch")
    require(len({str(s["id"]) for s in stations}) == len(stations), "duplicate station identity")
    require(all(number(s.get("lat"), 90) and number(s.get("lon"), 180) for s in stations),
            "invalid station coordinates")
    overview = build_overview(records)
    if check_overview:
        require(read(root / "overview.json") == overview, "overview differs from validated runs")
    return overview, {"sourceWaysWithRuns": len(way_indices), "runs": len(records),
                      "edges": sum(len(w["geometry"]) - 1 for w in records.values()),
                      "nodes": len(nodes), "stations": len(stations), "cells": len(cells)}


def build_overview(records):
    # Display geometry only, never graph input. Retain run identity so a split
    # way cannot disappear or be joined over a missing vertex.
    out = []
    for (wid, run), row in sorted(records.items()):
        g = row["geometry"]
        points = [[p["lat"], p["lon"]] for i, p in enumerate(g)
                  if i == 0 or i == len(g) - 1 or i % 8 == 0]
        out.append({"id": wid, "run": run, "tags": row["tags"], "geometry": points})
    return out


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=pathlib.Path)
    p.add_argument("--allow-prototype", action="store_true")
    p.add_argument("--allow-fixture", action="store_true")
    p.add_argument("--write-overview", action="store_true")
    args = p.parse_args()
    if args.write_overview:
        live = pathlib.Path(__file__).resolve().parents[1] / "data"
        require(not args.root.resolve().is_relative_to(live.resolve()), "refuse live data writes")
    overview, metrics = validate(args.root, allow_prototype=args.allow_prototype,
                                 allow_fixture=args.allow_fixture, check_overview=not args.write_overview)
    if args.write_overview:
        target = args.root / "overview.json"
        # No overwrite, including symlinks. Prototype only.
        with target.open("x", encoding="utf-8") as f:
            json.dump(overview, f, ensure_ascii=False, separators=(",", ":"))
    print(json.dumps(metrics, sort_keys=True))


if __name__ == "__main__":
    main()
