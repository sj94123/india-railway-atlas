"""Isolated v2 snapshot checks. Not a production promotion mechanism."""
import argparse
import collections
import copy
import hashlib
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


def digest(path):
    with pathlib.Path(path).open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def station_index(rows):
    require(isinstance(rows, list), "invalid station records")
    result = {}
    for row in rows:
        require(isinstance(row, dict) and "id" in row, "invalid station identity")
        key = str(row["id"])
        require(key not in result, "duplicate station identity")
        require(isinstance(row.get("tags"), dict), "invalid station tags")
        result[key] = row
    return result


# Provisional review threshold, not a deletion or official accuracy rule.
MATERIAL_MOVE_METRES = 250
REVIEW_TAGS = {"ref","railway:ref","railway","station","public_transport",
               "network","operator","gauge","railway:station_category"}

def retained_changes(old, current):
    changes = []
    for key in sorted(set(old) & set(current)):
        a,b = old[key],current[key]
        require(all(number(row.get("lat"),90) and number(row.get("lon"),180)
                    for row in (a,b)), "invalid retained station coordinates")
        lat1,lat2 = map(math.radians,(a["lat"],b["lat"]))
        dlat = lat2-lat1
        dlon = math.radians(b["lon"]-a["lon"])
        hav = math.sin(dlat/2)**2 + math.cos(lat1)*math.cos(lat2)*math.sin(dlon/2)**2
        metres = 6371000*2*math.asin(math.sqrt(min(1,max(0,hav))))
        tags = {k:{"before":a["tags"].get(k),"after":b["tags"].get(k)}
                for k in sorted(set(a["tags"]) | set(b["tags"]))
                if a["tags"].get(k) != b["tags"].get(k)}
        moved = (a["lat"],a["lon"]) != (b["lat"],b["lon"])
        if not moved and not tags:
            continue
        review = []
        if metres >= MATERIAL_MOVE_METRES:
            review.append("material-coordinate-move")
        if REVIEW_TAGS & tags.keys():
            review.append("scope-code-or-gauge-change")
        changes.append({"id":key,"before":[a["lat"],a["lon"]],"after":[b["lat"],b["lon"]],
                        "distanceMetres":round(metres,3),"tags":tags,"review":review})
    return changes


# Explicit v2 station projection; independent of extractor module/import side effects.

def restriction_tags(t):
    return {k:v for k,v in dict(t).items() if re.search('^(?:access|oneway|direction|train|rail|railway:(?:access|direction|preferred_direction|bidirectional|oneway)|vehicle|motor_vehicle|foot|bicycle|horse|motorcar|motorcycle|bus|psv|hgv|goods|taxi|tram|light_rail|subway|freight|passenger)(?::|$)',k) or re.search('(?:^|:)(?:conditional|forward|backward)$',k)}

SOURCE_STATION_TAGS = (
    "name","ref","railway:ref","railway","tracks","gauge","electrified","voltage",
    "frequency","maxspeed","service","construction","proposed","construction:railway",
    "proposed:railway","usage","station","public_transport","network","operator",
    "name:en","railway:station_category","bridge","tunnel","layer","disused",
    "abandoned","disused:railway","abandoned:railway",
)


def source_way_check(records, way_audit):
    """Compare one input way at a time; do not build a second nationwide graph."""
    seen = set()
    excluded = collections.Counter()
    excluded_ids = {}
    included = collections.Counter()
    lifecycle_keys = ("construction:railway", "proposed:railway",
                      "disused:railway", "abandoned:railway")

    def check(w):
        t = w.tags
        kind = t.get("railway")
        flags = [k for k in lifecycle_keys if t.get(k)]
        category = kind or "lifecycle"
        if flags:
            category += "|" + "|".join(flags)
        # Independently classify captured input, without importing the extractor.
        track_types = {"rail", "narrow_gauge"}
        states = {"construction", "proposed", "disused", "abandoned"}
        nonrail = {"platform", "subway", "tram", "light_rail", "monorail", "ferry",
                   "train_ferry", "funicular", "miniature", "preserved", "station", "halt"}
        service = t.get("service")
        claims = {t.get(k) for k in flags}
        if kind in states and t.get(kind):
            claims.add(t.get(kind))
        types = claims & track_types
        if kind in track_types:
            types.add(kind)
        reason = None
        if kind in {"station", "halt"}:
            reason = "station-area:" + category
        elif kind not in track_types | states and not flags:
            reason = "outside-policy:" + (kind or "untagged")
        elif service in {"siding", "spur", "yard"}:
            reason = "service:" + service + ":" + category
        elif kind is not None and kind not in track_types | states:
            reason = "nonrail-direct:" + category
        elif claims & nonrail:
            reason = "nonrail-lifecycle:" + category
        elif claims - track_types - {"yes", "no"}:
            reason = "unresolved-lifecycle:" + category
        elif len(types) > 1:
            reason = "conflicting-rail-type:" + category
        elif not types or any(t.get(k) not in track_types for k in flags):
            reason = "unresolved-lifecycle:" + category
        key = str(w.id)
        if reason is not None:
            require(key not in excluded_ids and key not in seen, "duplicate excluded input way")
            excluded[reason] += 1
            excluded_ids[key] = reason
            return
        require(key not in seen and key not in excluded_ids, f"duplicate included source way {key}")
        seen.add(key)
        require(key in way_audit, f"independent source way missing from audit {key}")
        included[category] += 1
        projected = {k: t[k] for k in SOURCE_STATION_TAGS if k in t}
        projected.update(restriction_tags(t))
        missing, ranges, run = [], [], []

        def flush():
            if len(run) >= 2:
                start = run[0]["vertexIndex"]
                ranges.append([start, len(run)])
                expected = {"id": w.id, "run": start, "type": "way",
                            "tags": projected, "geometry": run}
                require(records.get((w.id, start)) == expected,
                        f"independent source way fields mismatch {key}:{start}")
            run.clear()

        for i, n in enumerate(w.nodes):
            if not n.location.valid() or n.ref <= 0 or not (
                    number(n.location.lat, 90) and number(n.location.lon, 180)):
                missing.append(i)
                flush()
                continue
            run.append({"lat": round(n.location.lat, 6), "lon": round(n.location.lon, 6),
                        "nodeId": str(n.ref), "vertexIndex": i})
        flush()
        require(way_audit[key] == {"vertices": len(w.nodes), "invalid": missing, "runs": ranges},
                f"independent source way run audit mismatch {key}")

    def finish():
        require(seen == set(way_audit), "independent source way enumeration mismatch")
        return {"includedWays": len(seen), "includedCategories": dict(sorted(included.items())),
                "excludedCategories": dict(sorted(excluded.items())),
                "excludedWayIds": excluded_ids}

    return check, finish


def enumerate_source_stations(path, check_way=None):
    """Re-read source primitives and assembled areas, not the candidate audit.

    Area coordinates reproduce the documented vertex-mean display convention;
    they are not independent surveying evidence or station attachment locations.
    """
    import osmium
    candidates, emitted, rejected = {}, {}, {}

    def projection(obj):
        return {**{key: obj.tags[key] for key in SOURCE_STATION_TAGS if key in obj.tags},**restriction_tags(obj.tags)}

    class Source(osmium.SimpleHandler):
        def record(self, obj, kind):
            if obj.tags.get("railway") not in ("station","halt"):
                return None
            key = str(obj.id) if kind == "node" else f"osm-{kind}-{obj.id}"
            require(key not in candidates, "duplicate source station identity")
            candidates[key] = kind
            return key

        def node(self, n):
            key = self.record(n, "node")
            if key is None:
                return
            if not n.location.valid():
                rejected[key] = "invalid-node-location"
                return
            emitted[key] = {"id": n.id, "osm_type": "node",
                            "lat": round(n.location.lat, 6), "lon": round(n.location.lon, 6),
                            "tags": projection(n)}

        def way(self, w):
            self.record(w, "way")
            if check_way is not None:
                check_way(w)

        def relation(self, r):
            self.record(r, "relation")

        def area(self, a):
            if a.tags.get("railway") not in ("station","halt"):
                return
            kind = "way" if a.from_way() else "relation"
            key = f"osm-{kind}-{a.orig_id()}"
            require(key not in emitted and key not in rejected, "duplicate source station area")
            rings = []
            for ring in a.outer_rings():
                points = [(n.lat,n.lon) for n in ring if n.location.valid()]
                if len(points) > 1 and points[0] == points[-1]:
                    points = points[:-1]
                if points:
                    rings.append(points)
            if not rings:
                rejected[key] = "invalid-area-location"
                return
            points = max(rings,key=len)
            emitted[key] = {"id": key, "osm_type": kind,
                            "lat": round(sum(p[0] for p in points)/len(points),6),
                            "lon": round(sum(p[1] for p in points)/len(points),6),
                            "tags": projection(a)}

    Source().apply_file(str(path), locations=True, idx="flex_mem")
    require((set(emitted) | set(rejected)) <= set(candidates),
            "source area without station candidate")
    for key in set(candidates) - set(emitted) - set(rejected):
        require(candidates[key] != "node", "unaccounted source node")
        rejected[key] = "no-emitted-area"
    return candidates, emitted, rejected


def check_station_evidence(manifest, audit, stations, *, filtered_input, baseline, baseline_commit,
                           check_way=None):
    fixture = manifest["fixture"]
    evidence = manifest.get("inputEvidence")
    require(isinstance(evidence, dict)
            and isinstance(evidence.get("filteredInputSha256"), str)
            and re.fullmatch(r"[0-9a-f]{64}", evidence["filteredInputSha256"])
            and type(evidence.get("filteredInputBytes")) is int
            and evidence["filteredInputBytes"] > 0, "missing or invalid input evidence")
    require(fixture or filtered_input is not None, "external filtered input required")
    if filtered_input is not None:
        source = pathlib.Path(filtered_input)
        require(source.is_file() and source.stat().st_size == evidence["filteredInputBytes"]
                and digest(source) == evidence["filteredInputSha256"], "filtered input evidence mismatch")
    raw = station_index(audit.get("rawRecords"))
    final = station_index(stations)
    require(all(number(s.get("lat"),90) and number(s.get("lon"),180) for s in raw.values()),
            "invalid raw station coordinates")
    sources = collections.Counter(s.get("osm_type") for s in raw.values())
    require(set(sources) <= {"node","way","relation"} and dict(sources) == audit.get("raw_station_sources"),
            "raw station source count mismatch")
    candidates = audit.get("sourceStationCandidates")
    rejected = audit.get("rejectedStationIds")
    require(isinstance(candidates,dict) and isinstance(rejected,dict),
            "missing source station enumeration")
    require(set(candidates) == set(raw) | set(rejected) and not (set(raw) & set(rejected)),
            "source station accounting mismatch")
    require(all(candidates[k] == row["osm_type"] for k,row in raw.items()),
            "source station type mismatch")
    for k,reason in rejected.items():
        kind = candidates[k]
        require(kind in ("node","way","relation") and reason in
                (("invalid-node-location",) if kind == "node" else
                 ("invalid-area-location","no-emitted-area")), "invalid station rejection reason")
    if filtered_input is not None:
        source_candidates, source_raw, source_rejected = enumerate_source_stations(filtered_input, check_way=check_way)
        require(candidates == source_candidates,
                "independent source station enumeration mismatch")
        require(rejected == source_rejected, "independent source station rejection mismatch")
        require(raw == source_raw, "independent source station fields mismatch")
    merges = audit.get("duplicate_representations_removed")
    require(isinstance(merges,list), "missing station merge evidence")
    replay = copy.deepcopy(raw)
    removed = set()
    for merge in merges:
        kept, dropped = str(merge.get("kept")), str(merge.get("removed"))
        require(kept in final and kept in raw and dropped in raw and dropped not in final
                and dropped not in removed and kept != dropped, "invalid or repeated station merge")
        require(merge.get("kept_raw") == raw[kept] and merge.get("removed_raw") == raw[dropped]
                and merge.get("kept_before_merge") == replay[kept], "station merge raw evidence mismatch")
        tags = replay[kept]["tags"]
        other = raw[dropped]["tags"]
        conflicts = {k:{"kept":tags[k],"removed":value} for k,value in other.items()
                     if k in tags and tags[k] != value}
        require(merge.get("conflicting_tags") == conflicts, "station merge conflict evidence mismatch")
        for k,value in other.items():
            tags.setdefault(k,value)
        removed.add(dropped)
    require(set(raw) == set(final) | removed and not (set(final) & removed),
            "unaccounted raw station identities")
    require(all(replay[k] == row for k,row in final.items()), "final station merge replay mismatch")
    declared = manifest.get("baseline")
    coverage = audit.get("baselineCoverage")
    require(fixture or declared is not None, "missing baseline evidence")
    if declared is None:
        require(coverage is None and baseline is None and baseline_commit is None,
                "unexpected baseline evidence")
        return
    require(isinstance(declared,dict) and isinstance(coverage,dict)
            and coverage.get("baseline") == declared, "baseline evidence mismatch")
    require(baseline is not None and isinstance(baseline_commit,str)
            and re.fullmatch(r"[0-9a-f]{40}",baseline_commit)
            and declared.get("commit") == baseline_commit, "external pinned baseline required")
    baseline = pathlib.Path(baseline)
    bm, bs = baseline / "manifest.json", baseline / "stations.json"
    require(digest(bm) == declared.get("manifestSha256") and digest(bs) == declared.get("stationsSha256"),
            "baseline file evidence mismatch")
    old_manifest = read(bm)
    require(old_manifest.get("topologySchemaVersion") in (None,1)
            and not old_manifest.get("prototype") and not old_manifest.get("fixture"), "baseline is not legacy")
    old = station_index(read(bs))
    require(len(old) == old_manifest.get("stations") == audit.get("previous_records"),
            "baseline station count mismatch")
    require(coverage.get("missingRaw") == sorted(set(old)-set(raw))
            and coverage.get("missingFinal") == sorted(set(old)-set(final))
            and coverage.get("addedFinal") == sorted(set(final)-set(old)), "baseline identity coverage mismatch")
    changes = retained_changes(old,final)
    require(coverage.get("retainedFinalChanges") == changes,
            "baseline retained station changes mismatch")
    require(coverage.get("reviewRequiredIds") == [c["id"] for c in changes if c["review"]],
            "baseline station review flags mismatch")


def validate(root, *, allow_prototype=False, allow_fixture=False, check_overview=True,
             filtered_input=None, baseline=None, baseline_commit=None):
    root = pathlib.Path(root)
    manifest = read(root / "manifest.json")
    require(manifest.get("topologySchemaVersion") == 2, "expected v2 manifest")
    require(manifest.get("restrictionEvidenceVersion") == 1, "missing restriction source evidence version")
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
    policy = manifest.get("railEligibility")
    require(isinstance(policy, dict) and policy.get("version") == 2,
            "missing rail eligibility policy v2")
    excluded_ids = policy.get("excludedWayIds")
    require(isinstance(excluded_ids, dict) and all(NODE.fullmatch(k) and isinstance(reason, str)
            and reason for k, reason in excluded_ids.items()), "invalid excluded way evidence")
    require(not (set(excluded_ids) & set(way_audit)), "excluded way emitted")
    require(dict(collections.Counter(excluded_ids.values())) == policy.get("excludedCategories"),
            "excluded category counts mismatch")
    require(isinstance(station_audit.get("new_codes"), list) and
            all(isinstance(c, str) and c.strip() for c in station_audit["new_codes"]),
            "blank new station code")
    check_way, finish_ways = source_way_check(records, way_audit)
    check_station_evidence(manifest, station_audit, stations, filtered_input=filtered_input,
                           baseline=baseline, baseline_commit=baseline_commit, check_way=check_way)
    external_way_metrics = finish_ways() if filtered_input is not None else None
    if external_way_metrics is not None:
        require(external_way_metrics["excludedWayIds"] == excluded_ids and
                external_way_metrics["excludedCategories"] == policy["excludedCategories"],
                "independent source exclusion evidence mismatch")
    overview = build_overview(records)
    if check_overview:
        require(read(root / "overview.json") == overview, "overview differs from validated runs")
    metrics = {"sourceWaysWithRuns": len(way_indices), "runs": len(records),
                      "edges": sum(len(w["geometry"]) - 1 for w in records.values()),
                      "nodes": len(nodes), "stations": len(stations), "cells": len(cells),
                      "unresolvedStationAreas": sorted(k for k, reason in
                          station_audit["rejectedStationIds"].items() if reason == "no-emitted-area")}
    if external_way_metrics is not None:
        metrics["externalSourceWays"] = external_way_metrics
    return overview, metrics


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
    p.add_argument("--filtered-input", type=pathlib.Path)
    p.add_argument("--baseline", type=pathlib.Path)
    p.add_argument("--baseline-commit")
    args = p.parse_args()
    if args.write_overview:
        live = pathlib.Path(__file__).resolve().parents[1] / "data"
        require(not args.root.resolve().is_relative_to(live.resolve()), "refuse live data writes")
    overview, metrics = validate(args.root, allow_prototype=args.allow_prototype,
                                 allow_fixture=args.allow_fixture, check_overview=not args.write_overview,
                                 filtered_input=args.filtered_input, baseline=args.baseline,
                                 baseline_commit=args.baseline_commit)
    if args.write_overview:
        target = args.root / "overview.json"
        # No overwrite, including symlinks. Prototype only.
        with target.open("x", encoding="utf-8") as f:
            json.dump(overview, f, ensure_ascii=False, separators=(",", ":"))
    print(json.dumps(metrics, sort_keys=True))


if __name__ == "__main__":
    main()
