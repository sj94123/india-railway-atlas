"""Read-only identity audit of an OSM railway snapshot; not a jurisdiction census."""
import argparse
import collections
import json
import hashlib
import subprocess
import pathlib
import re

IR_ZONES = set("nr wr sr scr ecr nwr nfr er cr ner swr ncr ser wcr ecor secr kr ir".split())
IR_NAMES = {"indian railway", "indian railways", "konkan railway"}
IR_NAMES |= {f"{direction} railway{s}" for direction in (
    "northern", "western", "southern", "eastern", "central", "north central",
    "north eastern", "north western", "northeast frontier", "south central",
    "south eastern", "south western", "south east central", "west central",
    "east coast", "east central") for s in ("", "s")}
CODE = re.compile(r"[A-Z][A-Z0-9]{0,7}\Z")

def norm(value):
    return " ".join(str(value or "").casefold().split())

def classify(record):
    t = record.get("tags", {})
    n, o, m = (norm(t.get(k)) for k in ("network", "operator", "station"))
    evidence = []
    def add(scope, key):
        evidence.append({"scope": scope, "tag": key, "value": t[key]})
    for key, val in (("network", n), ("operator", o)):
        if re.search(r"\b(?:pakistan|bangladesh|nepal|sri lanka)\b", val) and (
            "rail" in val or "ministry" in val
        ) or "বাংলাদেশ রেল" in val:
            add("cross_border_network", key)
        elif "suburban" in val:
            add("suburban", key)
        elif "metro" in val or val in {"gmrc", "mahametro", "pmrda"}:
            add("metro", key)
        elif val in IR_ZONES or val in IR_NAMES:
            add("ir", key)
        elif val in {"rapidx", "namo bharat", "national capital region transport corporation",
                     "dfccil", "bhakra railways", "bhakra beas management board (bbmb)"}:
            add("other", key)
    if m in {"subway", "metro", "light_rail", "monorail"}:
        add("metro" if m in {"subway", "metro"} else "other", "station")
    scopes = {e["scope"] for e in evidence}
    # Suburban services can share an IR operator. Other conflicts are unresolved.
    if scopes == {"ir", "suburban"}:
        scopes = {"suburban"}
    scope = next(iter(scopes)) if len(scopes) == 1 else "unknown"
    return scope, evidence, len(scopes) > 1

def identity(record):
    t = record.get("tags", {})
    scope, evidence, conflict = classify(record)
    explicit = str(t.get("railway:ref") or "").strip().upper()
    generic = str(t.get("ref") or "").strip().upper()
    stop = norm(t.get("public_transport")) in {"stop_position", "platform"}
    # Format is a heuristic, not an official code authority. Preserve every raw
    # reference, including review-only values and alternatives to the preferred hint.
    refs = []
    for key, value in (("railway:ref", explicit), ("ref", generic)):
        if not value:
            continue
        disposition = ("review_unusual_format" if not CODE.fullmatch(value) else
                       "review_stop_or_platform" if stop and key == "ref" else
                       "candidate")
        refs.append({"tag": key, "raw": t[key], "normalized": value,
                     "disposition": disposition})
    candidates = list(dict.fromkeys(r["normalized"] for r in refs if r["disposition"] == "candidate"))
    candidate = candidates[0] if candidates else None
    source = next((r["tag"] for r in refs if r["disposition"] == "candidate"), None)
    ref_conflict = bool(explicit and generic and explicit != generic)
    if ref_conflict:
        status = "conflicting_refs"
    elif source == "railway:ref":
        status = "explicit_osm_candidate"
    elif source == "ref":
        status = "generic_unverified_candidate"
    elif refs:
        status = "stop_or_platform_ref" if stop else "non_code_format"
    else:
        status = "missing"
    name = str(t.get("name") or "").strip()
    english = str(t.get("name:en") or "").strip()
    return {"id": record["id"], "osm_type": record.get("osm_type", "unknown"),
            "scope": scope, "scope_evidence": evidence, "scope_labels": sorted({e["scope"] for e in evidence}),
            "scope_conflict": conflict,
            "jurisdiction": "unverified", "display_name": english or name or None,
            "name_status": "local_and_english" if name and english else "local_only" if name
            else "english_only" if english else "missing",
            "code_candidate": candidate, "code_source": source, "code_status": status,
            "raw_ref": t.get("ref"), "raw_railway_ref": t.get("railway:ref"),
            "ref_evidence": refs, "code_candidates": candidates, "ref_conflict": ref_conflict,
            "code_verified": False, "requires_ref_review": ref_conflict or bool(refs and stop) or
            any(r["disposition"] != "candidate" for r in refs),
            "lat": record["lat"], "lon": record["lon"]}

def audit(stations, old_audit, manifest):
    rows = [identity(s) for s in stations]
    ids = {str(s["id"]): s for s in rows}
    assert len(ids) == len(rows) == manifest["stations"] == old_audit["final_records"]
    groups = collections.defaultdict(list)
    for s in rows:
        for code in s["code_candidates"]:
            groups[code].append(s)
    legacy = {}
    for code, records in old_audit["ambiguous_codes"].items():
        members = [ids[str(s["id"])] for s in records]
        retained = [s for s in members if code in s["code_candidates"]]
        legacy[code] = {"members": members, "retained_candidate_count": len(retained),
                        "status": "still_ambiguous" if len(retained) > 1 else
                        "one_candidate_after_ref_screen" if retained else "no_candidate_after_ref_screen"}
    assert len(legacy) == len(old_audit["ambiguous_codes"])
    return {"snapshot_generated": manifest["generated"],
            "record_count": len(rows), "scope_counts": dict(collections.Counter(s["scope"] for s in rows)),
            "name_status_counts": dict(collections.Counter(s["name_status"] for s in rows)),
            "code_status_counts": dict(collections.Counter(s["code_status"] for s in rows)),
            "scope_conflicts": sum(s["scope_conflict"] for s in rows),
            "legacy_ambiguity_counts": dict(collections.Counter(g["status"] for g in legacy.values())),
            "legacy_ambiguity_groups": legacy,
            "candidate_collision_groups": {k: v for k, v in groups.items() if len(v) > 1},
            "new_candidate_collision_codes": sorted(k for k, v in groups.items() if len(v) > 1 and k not in legacy),
            "refs_requiring_review": sum(s["requires_ref_review"] for s in rows),
            "records": rows,
            "limitations": ["OSM tag evidence only; not verified official station codes or country boundaries.",
                            "Scope counts use a primary display bucket; scope_labels retains overlapping evidence.",
                            "Preferred candidate is a hint, not a canonical code; conflicts and review-only values must remain visible.",
                            "Cross-border means explicit foreign network/operator evidence, not physical jurisdiction.",
                            "No records deleted or merged; unknowns and contradictions remain visible."]}

def main():
    p = argparse.ArgumentParser()
    p.add_argument("--data", type=pathlib.Path, default=pathlib.Path("data"))
    p.add_argument("--output", type=pathlib.Path, required=True)
    a = p.parse_args()
    load = lambda n: json.loads((a.data / n).read_text(encoding="utf-8"))
    report = audit(load("stations.json"), load("station-audit.json"), load("manifest.json"))
    report["source_revision"] = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
    report["source_sha256"] = {n: hashlib.sha256((a.data / n).read_bytes()).hexdigest()
                               for n in ("stations.json", "station-audit.json", "manifest.json")}
    a.output.write_text(json.dumps(report, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(json.dumps({k: v for k, v in report.items() if k not in
                     {"records", "legacy_ambiguity_groups", "candidate_collision_groups"}}, ensure_ascii=False))
    print("Candidate collision groups:", len(report["candidate_collision_groups"]))
    print("Audit report SHA256:", hashlib.sha256(a.output.read_bytes()).hexdigest())
    # Known examples are diagnostics, not assertions tied to mutable OSM IDs.
    for code in ("RN", "STC", "NAD"):
        matches = [r for r in report["records"] if code in r["code_candidates"]]
        print("Snapshot diagnostic", code, json.dumps([{k: r[k] for k in ("id", "osm_type", "display_name", "scope", "code_status")} for r in matches], ensure_ascii=False))
    print("Snapshot diagnostic Hojai:", json.dumps([{k: r[k] for k in ("id", "display_name", "ref_evidence")} for r in report["records"] if "hojai" in (r["display_name"] or "").casefold()], ensure_ascii=False))

if __name__ == "__main__":
    main()
