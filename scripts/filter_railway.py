"""Candidate-only OSM filter policy and byte-level provenance; never publishes data."""
import argparse
import datetime
import hashlib
import json
import pathlib
import subprocess

# Acquisition intentionally retains lifecycle candidates including nonrail/ambiguous
# values, so the independent output verifier can account for their exclusions.
# This is not the rail geometry eligibility predicate.
POLICY_VERSION = 3
EXPRESSIONS = (
    "w/railway=rail,narrow_gauge,construction,proposed,disused,abandoned",
    "w/construction:railway",
    "w/proposed:railway",
    "w/disused:railway",
    "w/abandoned:railway",
    "nwr/railway=station,halt",
    # Retain all PT stop areas, even non-rail, mixed-mode and malformed types.
    "r/public_transport=stop_area",
)


def sha256(path):
    digest = hashlib.sha256()
    with pathlib.Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def command_text(*args):
    return subprocess.check_output(args, text=True).strip()


def object_record(obj, kind):
    """Copy OSM values while the iterator owns the backing object."""
    record = {"type": kind, "id": obj.id, "version": obj.version,
              "tags": dict(obj.tags)}
    if kind == "r":
        record["members"] = [{"type": m.type, "id": m.ref, "role": m.role}
                             for m in obj.members]
    elif kind == "w":
        record["nodes"] = [n.ref for n in obj.nodes]
    elif kind == "n":
        record["location"] = ([obj.location.lon, obj.location.lat]
                              if obj.location.valid() else None)
    return record


def stop_areas(path, observe=None, label=None):
    import osmium
    result = {}
    # Independent scan of raw relation entities, not the tags-filter output
    # and not a station/rail mode predicate. Retain malformed types for audit.
    if observe:
        observe(label + ':stop_areas', 'started')
    for obj in osmium.FileProcessor(str(path), osmium.osm.RELATION):
        if obj.tags.get("public_transport") != "stop_area":
            continue
        if obj.id in result:
            raise ValueError("Duplicate stop-area relation ID")
        result[obj.id] = object_record(obj, "r")
    if observe:
        observe(label + ":stop_areas", "completed")
    return result


def referenced_members(path, relations, observe=None, label=None):
    import osmium
    requested = {"n": set(), "w": set(), "r": set()}
    for relation in relations.values():
        for member in relation["members"]:
            requested[member["type"]].add(member["id"])
    result = {}
    # C++ ID filters avoid Python callbacks for every national node/way.
    # The type restriction is essential: OSM ID namespaces overlap.
    for kind, entities in (("n", osmium.osm.NODE), ("w", osmium.osm.WAY),
                           ("r", osmium.osm.RELATION)):
        if not requested[kind]:
            continue
        if observe:
            observe(label + ':members:' + kind, 'started')
        scan = osmium.FileProcessor(str(path), entities).with_filter(
            osmium.filter.IdFilter(requested[kind]))
        for obj in scan:
            key = kind + str(obj.id)
            if key in result:
                raise ValueError("Duplicate typed stop-area member ID: " + key)
            result[key] = object_record(obj, kind)
        if observe:
            observe(label + ':members:' + kind, 'completed')
    return result


def mode_signals(tags):
    # Explicit mode hints, not authority, gauge, ownership or IR eligibility.
    modes = {mode for mode in ("train", "bus", "subway", "light_rail",
                              "tram", "monorail", "trolleybus", "ferry")
             if tags.get(mode) == "yes"}
    if tags.get("railway") in ("rail", "narrow_gauge"):
        modes.add("train")
    railway_mode = {"tram_stop": "tram", "tram": "tram", "subway": "subway",
                    "light_rail": "light_rail", "monorail": "monorail"}
    for key in ("railway", "station"):
        value = tags.get(key)
        if value in railway_mode:
            modes.add(railway_mode[value])
    if tags.get("highway") == "bus_stop" or tags.get("amenity") == "bus_station":
        modes.add("bus")
    if tags.get("amenity") == "ferry_terminal":
        modes.add("ferry")
    return modes


def reconcile_stop_areas(raw, filtered, raw_members, filtered_members):
    """Reject acquisition losses/changes; separately expose source omissions."""
    if raw != filtered:
        raise ValueError("Raw/filtered stop-area relation inventory mismatch")
    if raw_members != filtered_members:
        raise ValueError("Raw/filtered typed member inventory mismatch")
    counts = {"train-only-signal": 0, "multi-mode-signal": 0,
              "other-mode-signal": 0, "unknown-mode": 0}
    summaries = []
    for rid, relation in sorted(raw.items()):
        missing = []
        modes = mode_signals(relation["tags"])
        for index, member in enumerate(relation["members"]):
            key = member["type"] + str(member["id"])
            if key not in raw_members:
                missing.append({"index": index, **member})
            else:
                modes.update(mode_signals(raw_members[key]["tags"]))
        category = ("multi-mode-signal" if len(modes) > 1 else
                    "train-only-signal" if modes == {"train"} else
                    "other-mode-signal" if modes else "unknown-mode")
        counts[category] += 1
        summaries.append({"id": rid, "version": relation["version"],
                          "validRelationType": relation["tags"].get("type") == "public_transport",
                          "modeSignals": sorted(modes), "coverageCategory": category,
                          "missingFromSource": missing})
    return {
        "schemaVersion": 1, "rawRelationCount": len(raw),
        "filteredRelationCount": len(filtered),
        "rawTypedMemberCount": len(raw_members),
        "filteredTypedMemberCount": len(filtered_members),
        "coverageCategories": counts,
        "invalidRelationTypeCount": sum(not row["validRelationType"] for row in summaries),
        "relationsWithMissingSourceMembers": sum(bool(row["missingFromSource"]) for row in summaries),
        "relationSummaries": summaries,
        "relations": [raw[rid] for rid in sorted(raw)],
        "memberInventory": dict(sorted(raw_members.items())),
        "scope": "direct stop-area members; not recursively verified membership or IR ownership",
    }


def audit_stop_areas(source, output, observe=None):
    raw = stop_areas(source, observe, 'raw')
    filtered = stop_areas(output, observe, 'filtered')
    # Check the exact relation IDs, versions, tags and ordered typed member roles.
    # Check direct member existence and contents independently in both files.
    return reconcile_stop_areas(raw, filtered, referenced_members(source, raw, observe, 'raw'),
                                referenced_members(output, raw, observe, 'filtered'))


def filter_candidate(source, output, evidence, expected_sha256, source_url=None, fixture=False, observe=None):
    source, output, evidence = map(lambda p: pathlib.Path(p).resolve(), (source, output, evidence))
    if len({source, output, evidence}) != 3 or output.exists() or evidence.exists():
        raise ValueError("Candidate paths must be distinct and outputs must not exist")
    if not fixture and (not source_url or not source_url.startswith("https://")):
        raise ValueError("Record the actual upstream HTTPS download URL")
    if fixture and source_url:
        raise ValueError("Synthetic fixture cannot claim an upstream URL")
    digest = sha256(source)
    if digest != expected_sha256:
        raise ValueError("Upstream SHA-256 does not match pinned input")
    timestamp = command_text("osmium", "fileinfo", "-g",
                             "header.option.osmosis_replication_timestamp", str(source))
    # Require an explicit PBF replication timestamp, not the local download time.
    if not timestamp or datetime.datetime.fromisoformat(timestamp.replace("Z", "+00:00")).tzinfo is None:
        raise ValueError("Upstream PBF lacks a timezone-aware replication timestamp")
    version = command_text("osmium", "--version")
    command = ["osmium", "tags-filter", str(source), *EXPRESSIONS, "-o", str(output)]
    if observe:
        observe('filter:tags-filter-command', 'started')
    subprocess.run(command, check=True)
    if observe:
        observe('filter:tags-filter-command', 'completed')
    associations = audit_stop_areas(source, output, observe)
    if sha256(source) != digest:
        raise ValueError("Upstream input changed while filtering")
    policy = {"version": POLICY_VERSION, "expressions": list(EXPRESSIONS),
              "includeReferencedObjects": True, "role": "broad-acquisition",
              "eligibleOutputPolicyVersion": 2}
    report = {
        "schemaVersion": 1, "fixture": fixture, "policy": policy,
        "stopAreaInventory": associations,
        "policySha256": hashlib.sha256(json.dumps(policy, sort_keys=True, separators=(",", ":")).encode()).hexdigest(),
        "upstream": {"url": source_url, "sha256": digest, "bytes": source.stat().st_size,
                     "replicationTimestamp": timestamp},
        "filter": {"command": command, "osmiumVersion": version},
        "filtered": {"sha256": sha256(output), "bytes": output.stat().st_size},
    }
    # Evidence is written only after a successful filter and immutable-input check.
    with evidence.open("x", encoding="utf-8") as stream:
        json.dump(report, stream, indent=2, sort_keys=True)
        stream.write("\n")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=pathlib.Path)
    parser.add_argument("output", type=pathlib.Path)
    parser.add_argument("evidence", type=pathlib.Path)
    parser.add_argument("--expected-sha256", required=True)
    parser.add_argument("--source-url")
    parser.add_argument("--fixture", action="store_true")
    args = parser.parse_args()
    filter_candidate(args.source, args.output, args.evidence, args.expected_sha256,
                     source_url=args.source_url, fixture=args.fixture)
