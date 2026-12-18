"""Offline regional diagnostic preparation. No acquisition, deployment or routing."""
import hashlib
import json
import time
from collections import defaultdict

CASES = {"INDB": 560706957, "DWX": 664210317, "KMJ": 784366653,
         "MRDD": 1596324999, "GPC": 2053311072}
OUTSIDE = "GHB HGY SFMU MRHA DOZ SONR DGA DUMK VNA".split()
LIMIT = 20000
REF_LIMIT = 200000
WAY_VALUES = {"rail", "narrow_gauge", "construction", "proposed", "disused", "abandoned"}
LIFECYCLE = "construction:railway proposed:railway disused:railway abandoned:railway".split()


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"),
                                     ensure_ascii=True).encode()).hexdigest()


def check(deadline):
    if time.monotonic() >= deadline:
        raise ValueError("scan_budget")


def bounded(records):
    if len(records) > LIMIT:
        raise ValueError("record_cap")
    if sum(len(r.get("refs", ())) for r in records.values()) > REF_LIMIT:
        raise ValueError("reference_cap")


class Records(dict):
    refs = 0
    tag_chars = 0


def store(records, row):
    key = row["key"]
    if key in records:
        raise ValueError("duplicate_typed_id")
    if len(records) >= LIMIT or len(row.get("refs", ())) > REF_LIMIT:
        raise ValueError("record_cap")
    records.tag_chars += sum(len(k) + len(v) for k, v in row["tags"].items())
    if records.tag_chars > 8 * 1024 * 1024:
        raise ValueError("tag_budget")
    records.refs += len(row.get("refs", ()))
    if records.refs > REF_LIMIT:
        raise ValueError("reference_cap")
    records[key] = row


def codes(row):
    t = row["tags"]
    return {str(t.get(k, "")).strip().upper() for k in ("railway:ref", "ref")} - {""}


def station_like(row):
    t = row["tags"]
    return (t.get("railway") in ("station", "halt", "stop", "platform") or
            t.get("public_transport") in ("station", "stop_position", "platform"))


def seed(code):
    return ("n", CASES[code])


def acquisition_way(row):
    tags = row["tags"]
    return tags.get("railway") in WAY_VALUES or any(k in tags for k in LIFECYCLE)


def inventory(read, deadline):
    candidates, areas = Records(), Records()
    seeds = {seed(c) for c in CASES}
    for row in read("inventory", None):
        check(deadline)
        if row["key"] in seeds or (station_like(row) and codes(row) & CASES.keys()):
            store(candidates, row)
        if row["key"][0] == "r" and row["tags"].get("public_transport") == "stop_area":
            store(areas, row)
    bounded(candidates)
    bounded(areas)
    return candidates, areas


def roots_for(code, candidates, areas):
    exact = {k for k, v in candidates.items() if station_like(v) and code in codes(v)}
    roots = {seed(code)} | exact
    # Reverse typed parent stop-area closure, including competing areas sharing
    # direct members. A clipped or oversized closure cannot qualify a case.
    parents = defaultdict(set)
    for key, row in areas.items():
        for ref in row["refs"]:
            parents[tuple(ref[:2])].add(key)
    related, seen, pending = set(), set(), list(roots)
    while pending:
        key = pending.pop()
        if key in seen:
            continue
        seen.add(key)
        if len(seen) > LIMIT:
            raise ValueError("parent_closure_cap")
        for parent in parents.get(key, set()) | ({key} if key in areas else set()):
            if parent not in related:
                related.add(parent)
                pending.extend(tuple(ref[:2]) for ref in areas[parent]["refs"])
                pending.append(parent)
    return roots, exact, related, seen


def closure(read, roots, deadline):
    records = Records()
    pending = set(roots)
    missing = set()
    for _ in range(5):
        check(deadline)
        if not pending:
            return records, missing
        if len(pending) > REF_LIMIT:
            raise ValueError("dependency_cap")
        found = set()
        for row in read("ids", pending):
            check(deadline)
            if row["key"] not in pending:
                raise ValueError("reader_scope")
            store(records, row)
            found.add(row["key"])
        bounded(records)
        missing.update(pending - found)
        pending = {tuple(ref[:2]) for key in found for ref in records[key].get("refs", ())}
        pending -= records.keys() | missing
    if pending:
        raise ValueError("dependency_depth")
    return records, missing


def scan_ways(read, anchors, deadline):
    ways, occurrences = Records(), {}
    count = 0
    for row in read("ways", anchors):
        check(deadline)
        count += 1
        refs = row["refs"]
        hits = [(i, tuple(r[:2])) for i, r in enumerate(refs) if tuple(r[:2]) in anchors]
        if not hits:
            continue
        store(ways, row)
        for i, key in hits:
            if len(occurrences) >= REF_LIMIT:
                raise ValueError("occurrence_cap")
            occurrences[(row["key"][1], i)] = (key, len(refs),
                tuple(refs[i-1][:2]) if i else None,
                tuple(refs[i+1][:2]) if i+1 < len(refs) else None,
                row["version"], acquisition_way(row))
    bounded(ways)
    return ways, occurrences, count


def project(records, roots):
    present, missing, pending = {}, set(), set(roots)
    while pending:
        key = pending.pop()
        if key in present or key in missing:
            continue
        if key not in records:
            missing.add(key)
            continue
        present[key] = records[key]
        pending.update(tuple(r[:2]) for r in records[key].get("refs", ()))
    return present, missing


def report(raw, filtered, deadline):
    rc, ra = inventory(raw, deadline)
    fc, fa = inventory(filtered, deadline)
    rr = {code: roots_for(code, rc, ra) for code in CASES}
    fr = {code: roots_for(code, fc, fa) for code in CASES}
    # Scan the same union in both extracts, including direct seeds with no claim.
    anchors = {key for result in (*rr.values(), *fr.values())
               for key in result[3] if key[0] == "n"}
    rw, ri, rn = scan_ways(raw, anchors, deadline)
    fw, fi, fn = scan_ways(filtered, anchors, deadline)
    if any(k not in rw or rw[k] != v for k, v in fw.items()):
        raise ValueError("filtered_incident_way_mismatch")
    if any(acquisition_way(v) and k not in fw for k, v in rw.items()):
        raise ValueError("acquisition_way_lost")
    if any(k not in ri or ri[k] != v for k, v in fi.items()):
        raise ValueError("filtered_occurrence_mismatch")
    # One shared dependency closure per source, then case-specific projection.
    all_roots = lambda groups, ways: set(ways) | set().union(*(v[0] | v[2] for v in groups.values()))
    all_raw, _ = closure(raw, all_roots(rr, rw), deadline)
    all_filtered, _ = closure(filtered, all_roots(fr, fw), deadline)
    result = {}
    for code in CASES:
        check(deadline)
        roots, exact, areas, related = rr[code]
        froots, fexact, fareas, frelated = fr[code]
        nodes = {k for k in related | frelated if k[0] == "n"}
        raw_rows = sorted((k, v) for k, v in ri.items() if v[0] in nodes)
        filtered_rows = sorted((k, v) for k, v in fi.items() if v[0] in nodes)
        way_keys = {("w", k[0]) for k, _ in raw_rows}
        fway_keys = {("w", k[0]) for k, _ in filtered_rows}
        raw_deps, raw_missing = project(all_raw, roots | areas | way_keys)
        f_deps, f_missing = project(all_filtered, froots | fareas | fway_keys)
        # Whole typed records include ordered relation roles/way nodes, versions
        # and tags. No raw tag values or contributor metadata leave this scanner.
        changed = sum(raw_deps[k] != f_deps[k] for k in raw_deps.keys() & f_deps.keys())
        seed_record = rc.get(seed(code))
        explicit = {tuple(ref[:2]) for a in areas
                    if any(tuple(r[:2]) == seed(code) for r in ra[a]["refs"])
                    for ref in ra[a]["refs"] if ref[0] == "n" and len(ref) == 3
                    and ref[2] in ("stop", "stop_entry_only", "stop_exit_only")}
        explicit -= {seed(code)}
        code_only = {k for k in exact if k[0] == "n"} - explicit - {seed(code)}
        # Acquisition is a broad source predicate, not eligible railway routing.
        def incidence_counts(rows):
            direct = [(k, v) for k, v in rows if v[0] == seed(code)]
            return {"allWay": len(rows), "acquisition": sum(v[5] for _, v in rows),
                    "outsideAcquisition": sum(not v[5] for _, v in rows),
                    "directAllWay": len(direct),
                    "directAcquisition": sum(v[5] for _, v in direct),
                    "directOutsideAcquisition": sum(not v[5] for _, v in direct)}
        result[code] = {"rawIncidenceCounts": incidence_counts(raw_rows),
            "filteredIncidenceCounts": incidence_counts(filtered_rows),
            "rawParentAreaLoss": len(areas - fareas),
            "rawExactCodeObjectLoss": len(exact - fexact),
            "seedFilteredPresent": seed(code) in fc,
            "seedStationLike": bool(seed_record and station_like(seed_record)),
            "seedLocationPresent": bool(seed_record and seed_record.get("location") is not None),
            "seedId": CASES[code], "seedPresent": seed_record is not None,
            "seedExactCode": bool(seed_record and codes(seed_record) == {code}),
            "rawExactCodeObjects": sorted(exact), "filteredExactCodeObjects": sorted(fexact),
            "rawParentAreas": sorted(areas), "filteredParentAreas": sorted(fareas),
            "rawDirectOccurrences": sum(v[0] == seed(code) for _, v in raw_rows),
            "rawExplicitRoleOccurrences": sum(v[0] in explicit for _, v in raw_rows),
            "rawCodeOnlyOccurrences": sum(v[0] in code_only for _, v in raw_rows),
            "rawOtherOccurrences": sum(v[0] not in explicit | code_only | {seed(code)} for _, v in raw_rows),
            "rawOccurrences": len(raw_rows), "filteredOccurrences": len(filtered_rows),
            "rawIncidenceSha256": digest(raw_rows), "filteredIncidenceSha256": digest(filtered_rows),
            "rawDependencies": len(raw_deps), "rawMissingDependencies": len(raw_missing),
            "filteredMissingDependencies": len(f_missing), "changedSharedDependencies": changed,
            "status": "unknown-not-routing-evidence"}
    out = {"schema": "regional-scanner-91-draft", "cases": result,
           "outsideNotTested": OUTSIDE, "rawWaysScanned": rn, "filteredWaysScanned": fn,
           "qualifiedCases": 0, "automaticRoutingCredit": 0, "officialVerification": False}
    if len(json.dumps(out, ensure_ascii=True).encode()) > 16 * 1024:
        raise ValueError("report_cap")
    return out


def osmium_reader(path):
    """Lazy local-PBF adapter; no downloader. Requires pyosmium on a reviewed runner."""
    import osmium
    def read(mode, wanted):
        wanted = set(wanted or ())
        ids = {k[1] for k in wanted}
        mask = osmium.osm.WAY if mode == "ways" else (osmium.osm.NODE | osmium.osm.WAY | osmium.osm.RELATION)
        scan = osmium.FileProcessor(str(path), mask)
        if mode == "ids":
            scan = scan.with_filter(osmium.filter.IdFilter(ids))
        seeds = {seed(c) for c in CASES}
        for obj in scan:
            kind = "n" if obj.is_node() else "w" if obj.is_way() else "r"
            key = (kind, obj.id)
            if mode == "ids" and key not in wanted:
                continue
            tags = dict(obj.tags)
            if mode == "inventory":
                hint = {"key": key, "tags": tags}
                if (key not in seeds and
                    not (station_like(hint) and codes(hint) & CASES.keys()) and
                    not (kind == "r" and tags.get("public_transport") == "stop_area")):
                    # Yield an inexpensive tick so the elapsed deadline is checked.
                    yield {"key": key, "tags": {}, "refs": (), "version": obj.version}
                    continue
            if mode == "ways" and not any(("n", n.ref) in wanted for n in obj.nodes):
                yield {"key": key, "tags": {}, "refs": (), "version": obj.version}
                continue
            if sum(len(k) + len(v) for k, v in tags.items()) > 32768:
                raise ValueError("tag_cap")
            refs = ([("n", n.ref) for n in obj.nodes] if kind == "w" else
                    [(m.type, m.ref, m.role) for m in obj.members] if kind == "r" else [])
            if len(refs) > REF_LIMIT:
                raise ValueError("reference_cap")
            yield {"key": key, "tags": tags, "refs": refs, "version": obj.version,
                   "timestamp": str(obj.timestamp),
                   "location": ([obj.location.lon, obj.location.lat] if kind == "n" and obj.location.valid() else None)}
    return read
