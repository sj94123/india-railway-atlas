"""Bind explicit raw stop-area claims to retained station identities.

This is NOT an anchor resolver. Pending claims require independently complete
track incidence, compatible scope/gauge/grade and direction evidence before
the routing engine can use them. No coordinate or station-code alias inference.
"""
from collections import defaultdict, Counter


def station_claims(evidence, stations, audit):
    inv = evidence["stopAreaInventory"]
    members = inv["memberInventory"]
    summaries = {r["id"]: r for r in inv["relationSummaries"]}
    kinds = {"n": "node", "w": "way", "r": "relation"}
    def source_id(obj):
        kind = kinds[obj["type"]]
        return str(obj["id"]) if kind == "node" else f"osm-{kind}-{obj['id']}"
    def station_member(obj):
        tags = obj["tags"]
        return tags.get("railway") in ("station", "halt") and tags.get("public_transport") != "stop_position"
    def stop_member(obj):
        tags = obj["tags"]
        return obj["type"] == "n" and (tags.get("railway") == "stop" or tags.get("public_transport") == "stop_position")
    final = {}
    for row in stations:
        ident = str(row["id"])
        if ident in final:
            raise ValueError("duplicate final station identity")
        final[ident] = row
    removed = {}
    for row in audit["duplicate_representations_removed"]:
        old, kept = str(row["removed"]), str(row["kept"])
        if old in removed or old in final or kept not in final:
            raise ValueError("invalid station alias accounting")
        removed[old] = kept
    by_station = defaultdict(list)
    by_stop = defaultdict(set)
    ledger = []
    for relation in sorted(inv["relations"], key=lambda x: x["id"]):
        rid = relation["id"]
        summary = summaries[rid]
        reasons, station_rows, stop_rows, targets = set(), [], [], set()
        if not summary["validRelationType"]:
            reasons.add("invalid-relation-type")
        if summary["coverageCategory"] != "train-only-signal":
            reasons.add("mode-unresolved-or-mixed")
        if summary["missingFromSource"]:
            reasons.add("missing-source-member")
        for member in relation["members"]:
            obj = members.get(member["type"] + str(member["id"]))
            if obj is None:
                continue
            role = member["role"]
            if station_member(obj):
                ident = source_id(obj)
                station_rows.append({"sourceId": ident, "type": kinds[obj["type"]],
                                     "version": obj["version"], "role": role, "tags": obj["tags"]})
                if role not in ("", "station"):
                    reasons.add("conflicting-station-role")
                if ident in final and final[ident].get("osm_type") == kinds[obj["type"]]:
                    targets.add(ident)
                elif ident in removed:
                    targets.add(removed[ident])
                    reasons.add("unreviewed-dedup-alias")
                else:
                    reasons.add("station-not-retained")
            if stop_member(obj):
                node = str(obj["id"])
                by_stop[node].add(rid)
                if role not in ("stop", "stop_entry_only", "stop_exit_only"):
                    reasons.add("conflicting-stop-role")
                if obj["location"] is None:
                    reasons.add("missing-stop-location")
                stop_rows.append({"nodeId": node, "version": obj["version"],
                                  "role": role, "location": obj["location"], "tags": obj["tags"]})
            elif role in ("stop", "stop_entry_only", "stop_exit_only"):
                reasons.add("invalid-stop-member")
        if len(station_rows) != 1 or len(targets) != 1:
            reasons.add("station-identity-not-unique")
        if not stop_rows:
            reasons.add("no-explicit-stop")
        if len({s["nodeId"] for s in stop_rows}) != len(stop_rows):
            reasons.add("duplicate-stop-claim")
        item = {"relationId": rid, "relationVersion": relation["version"],
                "stationMembers": station_rows, "stopMembers": stop_rows,
                "reasons": sorted(reasons)}
        ledger.append((item, targets))
    for item, targets in ledger:
        if any(len(by_stop[s["nodeId"]]) > 1 for s in item["stopMembers"]):
            item["reasons"] = sorted(set(item["reasons"]) | {"multiple-relation-stop-claim"})
        for ident in targets:
            by_station[ident].append(item)
    rows = {}
    for ident, claims in sorted(by_station.items()):
        reasons = {r for claim in claims for r in claim["reasons"]}
        if len(claims) != 1:
            reasons.add("multiple-station-relations")
        rows[ident] = {"status": "unresolved" if reasons else "explicit-claim-pending-incidence",
                       "reasons": sorted(reasons), "claims": claims}
    return {"schemaVersion": 1, "sourceSha256": evidence["upstream"]["sha256"],
            "filteredInputSha256": evidence["filtered"]["sha256"],
            "relationCount": len(ledger),
            "unmappedRelationCount": sum(not targets for _, targets in ledger),
            "stationCount": len(final),
            "unlistedStationStatus": "no-retained-explicit-claim",
            "counts": dict(Counter(row["status"] for row in rows.values())),
            "stations": rows, "createsGraphEdges": False, "officialVerification": False}
