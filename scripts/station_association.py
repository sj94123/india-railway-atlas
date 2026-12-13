"""Fixture-only OSM stop-area association contract; no acquisition or routing.

Input is a single source-bound inventory of typed, versioned raw objects,
reviewed station aliases and independently checked track-node incidence.
The caller must establish inventory completeness, normalized network scope,
track eligibility and grade incidence from the same source; this module does
not establish those facts. Output is association evidence, not official data
or permission to create graph edges. Unknown evidence fails closed.
"""
import hashlib
import json
import re
from collections import Counter, defaultdict


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"),
                                     ensure_ascii=False, allow_nan=False).encode()).hexdigest()


def key(row):
    kind, ident = row["type"], row["id"]
    if kind not in ("node", "way", "relation") or not re.fullmatch(r"[1-9][0-9]*", str(ident)):
        raise ValueError("invalid typed OSM identity")
    return f"{kind}/{ident}"


def known(value):
    return isinstance(value, str) and bool(value.strip()) and value not in ("unknown", "ambiguous")


def associate(inventory):
    source = inventory["sourceSha256"]
    if not re.fullmatch(r"[0-9a-f]{64}", source):
        raise ValueError("invalid source hash")
    objects = {}
    for row in inventory["objects"]:
        ref = key(row)
        if ref in objects or type(row.get("version")) is not int or row["version"] < 1:
            raise ValueError("duplicate or unversioned object")
        objects[ref] = row
    aliases = defaultdict(set)
    for row in inventory["aliases"]:
        aliases[row["member"]].add(row["station"])
    incidence = defaultdict(list)
    for edge in inventory["incidence"]:
        if edge.get("sourceSha256") != source:
            raise ValueError("mixed snapshot incidence")
        incidence[edge["node"]].append(edge)
    results = []
    for ref, relation in objects.items():
        if relation["type"] != "relation" or relation.get("tags", {}).get("public_transport") != "stop_area":
            continue
        reasons, stations, stops = set(), set(), set()
        ledger = []
        for index, member in enumerate(relation["members"]):
            mid, role = key(member), member.get("role")
            obj = objects.get(mid)
            tags = obj.get("tags", {}) if obj else {}
            is_station = tags.get("railway") in ("station", "halt") and tags.get("public_transport") != "stop_position"
            is_stop = tags.get("public_transport") == "stop_position" or tags.get("railway") == "stop"
            action = "other-member"
            if obj is None:
                reasons.add("missing-member")
                action = "missing"
            elif is_station and role in ("", "station"):
                targets = aliases.get(mid, {mid})
                if len(targets) != 1:
                    reasons.add("alias-collision")
                else:
                    target = next(iter(targets))
                    canonical = objects.get(target, {})
                    if (not known(obj.get("scope")) or canonical.get("scope") != obj["scope"]
                            or canonical.get("tags", {}).get("railway") not in ("station", "halt")):
                        reasons.add("alias-or-station-scope-unresolved")
                    else:
                        stations.add(target)
                action = "station"
            elif is_stop and role in ("stop", "stop_entry_only", "stop_exit_only") and obj["type"] == "node":
                stops.add(mid)
                action = "stop"
            elif is_station or is_stop or role in (None, "station", "stop", "stop_entry_only", "stop_exit_only"):
                reasons.add("conflicting-member-role")
                action = "conflict"
            ledger.append({"index": index, "ref": mid, "role": role, "version": obj.get("version") if obj else None,
                           "action": action})
        if len(stations) != 1:
            reasons.add("station-identity-not-unique")
        if not stops:
            reasons.add("no-explicit-stop")
        anchors = []
        station = objects[next(iter(stations))] if len(stations) == 1 else {}
        for stop in sorted(stops):
            obj = objects[stop]
            scope, gauge = station.get("scope"), inventory.get("requestedGauge")
            if not known(scope) or obj.get("scope") != scope or not known(gauge):
                reasons.add("stop-scope-or-gauge-unresolved")
                continue
            if any(x.get("gauge") not in (None, gauge) for x in (station, obj)):
                reasons.add("station-or-stop-gauge-conflict")
                continue
            edges = incidence.get(stop, [])
            if not edges or any(e.get("complete") is not True or e.get("gradeCompatible") is not True for e in edges):
                reasons.add("incomplete-or-conflicting-incidence")
                continue
            if any(e.get("scope") != scope or e.get("gauge") != gauge or e.get("eligible") is not True
                   or not known(e.get("edgeId")) for e in edges):
                reasons.add("incompatible-track-evidence")
                continue
            anchors.append({"node": stop, "edgeIds": sorted({e["edgeId"] for e in edges})})
        results.append({"relation": ref, "version": relation["version"], "members": ledger,
                        "stationCandidates": sorted(stations), "stopCandidates": sorted(stops),
                        "status": "unresolved" if reasons else "osm-associated",
                        "reasons": sorted(reasons), "anchors": [] if reasons else anchors})
    report = {"schemaVersion": 1, "sourceSha256": source, "inventorySha256": digest(inventory),
              "counts": dict(Counter(r["status"] for r in results)), "relations": results,
              "relationCount": len(results), "memberCount": sum(len(r["members"]) for r in results),
              "officialVerification": False, "createsGraphEdges": False}
    report["evidenceSha256"] = digest(report)
    return report
