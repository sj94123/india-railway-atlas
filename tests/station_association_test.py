"""Independent raw-member accounting and synthetic association adversaries."""
import copy
import unittest
from station_association import associate, digest

SOURCE = "a" * 64


def fixture():
    return {"sourceSha256": SOURCE, "requestedGauge": "1676", "aliases": [],
            "objects": [
                {"type": "node", "id": 1, "version": 2, "scope": "IR", "tags": {"railway": "station"}},
                {"type": "node", "id": 2, "version": 3, "scope": "IR", "tags": {"public_transport": "stop_position"}},
                {"type": "node", "id": 3, "version": 1, "scope": "IR", "tags": {"railway": "stop"}},
                {"type": "relation", "id": 1, "version": 5, "tags": {"public_transport": "stop_area"},
                 "members": [{"type": "node", "id": 1, "role": ""}, {"type": "node", "id": 2, "role": "stop"},
                             {"type": "node", "id": 3, "role": "stop_exit_only"}]}],
            "incidence": [{"node": f"node/{n}", "sourceSha256": SOURCE, "edgeId": f"way/{n}:0:0",
                           "scope": "IR", "gauge": "1676", "complete": True, "eligible": True,
                           "gradeCompatible": True} for n in (2, 3)]}


class AssociationTest(unittest.TestCase):
    def check(self, data, reason=None):
        report = associate(data)
        # Oracle is the input member inventory, not derived anchors or ledger.
        raw = [r for r in data["objects"] if r["type"] == "relation" and r["tags"].get("public_transport") == "stop_area"]
        self.assertEqual(report["relationCount"], len(raw))
        self.assertEqual(report["memberCount"], sum(len(r["members"]) for r in raw))
        result = report["relations"][0]
        self.assertEqual([(m["ref"], m["role"]) for m in result["members"]],
                         [(f'{m["type"]}/{m["id"]}', m.get("role")) for m in raw[0]["members"]])
        self.assertFalse(report["createsGraphEdges"])
        self.assertFalse(report["officialVerification"])
        self.assertEqual(report["evidenceSha256"], digest({k: v for k, v in report.items() if k != "evidenceSha256"}))
        if reason:
            self.assertEqual(result["status"], "unresolved")
            self.assertIn(reason, result["reasons"])
            self.assertEqual(result["anchors"], [])
        else:
            self.assertEqual(result["status"], "osm-associated")
            self.assertEqual([a["node"] for a in result["anchors"]], ["node/2", "node/3"])
        return result

    def test_empty_role_typed_ids_separate_stops(self):
        anchors = self.check(fixture())["anchors"]
        self.assertEqual([a["memberRoles"] for a in anchors], [["stop"], ["stop_exit_only"]])
        self.assertEqual([a["directionEligibility"] for a in anchors], ["not-established"] * 2)

    def test_reviewed_alias(self):
        d = fixture(); d["objects"].append(dict(d["objects"][0], id=4))
        d["aliases"] = [{"member": "node/1", "station": "node/4", "review": "fixture"}]
        self.assertEqual(self.check(d)["stationCandidates"], ["node/4"])

    def test_adversaries(self):
        for field, value, reason in [("scope", "metro", "incompatible-track-evidence"),
                                     ("gauge", "1000", "incompatible-track-evidence"),
                                     ("complete", False, "incomplete-or-conflicting-incidence"),
                                     ("gradeCompatible", False, "incomplete-or-conflicting-incidence"),
                                     ("eligible", False, "incompatible-track-evidence")]:
            with self.subTest(field=field):
                d = fixture(); d["incidence"][0][field] = value; self.check(d, reason)
        d = fixture(); d["objects"][1]["scope"] = "metro"; self.check(d, "stop-scope-or-gauge-unresolved")
        d = fixture(); d["objects"][1]["gauge"] = "1000"; self.check(d, "station-or-stop-gauge-conflict")
        d = fixture(); d["objects"][3]["members"][1]["role"] = ""; self.check(d, "conflicting-member-role")
        d = fixture(); d["objects"][3]["members"][1]["id"] = 99; self.check(d, "missing-member")
        d = fixture(); d["incidence"] = []; self.check(d, "incomplete-or-conflicting-incidence")
        d = fixture(); d["objects"].append(dict(d["objects"][0], id=4)); d["objects"][3]["members"].append({"type": "node", "id": 4, "role": "station"}); self.check(d, "station-identity-not-unique")
        d = fixture(); d["aliases"] = [{"member": "node/1", "station": f"node/{n}"} for n in (4, 5)]; self.check(d, "alias-collision")
        d = fixture(); d["objects"].append(dict(d["objects"][0], id=4, scope="metro")); d["aliases"] = [{"member": "node/1", "station": "node/4"}]; self.check(d, "alias-or-station-scope-unresolved")

    def test_global_ownership(self):
        d = fixture()
        d["objects"].append(dict(d["objects"][0], id=4))
        other = copy.deepcopy(d["objects"][3])
        other["id"] = 2
        other["members"][0]["id"] = 4
        d["objects"].append(other)
        report = associate(d)
        self.assertEqual(report["counts"], {"unresolved": 2})
        self.assertEqual(len(report["ownershipConflicts"]), 2)
        for row in report["relations"]:
            self.assertIn("global-stop-ownership-conflict", row["reasons"])
            self.assertEqual(row["anchors"], [])
        # Same canonical station and identical roles can be corroborating claims.
        other["members"][0]["id"] = 1
        self.assertEqual(associate(d)["counts"], {"osm-associated": 2})
        # Same station, contradictory directional role is not corroboration.
        other["members"][1]["role"] = "stop_entry_only"
        self.assertEqual(associate(d)["counts"], {"unresolved": 2})
        # Missing station in a competing claim must not let the valid one win.
        other["members"][0]["id"] = 999
        self.assertEqual(associate(d)["counts"], {"unresolved": 2})
        # Order of relations must not decide the winning claimant.
        d["objects"].reverse()
        self.assertEqual(associate(d)["counts"], {"unresolved": 2})

    def test_alias_review_and_canonical_stop(self):
        d = fixture()
        target = dict(d["objects"][0], id=4)
        d["objects"].append(target)
        d["aliases"] = [{"member": "node/1", "station": "node/4"}]
        self.check(d, "alias-review-unresolved")
        d["aliases"][0]["review"] = "unreviewed"
        self.check(d, "alias-review-unresolved")
        d["aliases"][0]["review"] = "fixture"
        target["tags"] = {"railway": "station", "public_transport": "stop_position"}
        self.check(d, "alias-or-station-scope-unresolved")
        target["tags"] = {"railway": "station"}
        d["aliases"].append({"member": "node/4", "station": "node/1", "review": "fixture"})
        self.check(d, "alias-chain-unresolved")

    def test_duplicate_incidence_and_roles(self):
        d = fixture()
        d["incidence"].append(copy.deepcopy(d["incidence"][0]))
        self.check(d, "duplicate-track-incidence")
        d["incidence"][-1]["gradeCompatible"] = False
        self.check(d, "incomplete-or-conflicting-incidence")
        d = fixture()
        d["objects"][3]["members"].append({"type": "node", "id": 2, "role": "stop_entry_only"})
        self.check(d, "duplicate-or-conflicting-stop-role")
        d = fixture()
        d["incidence"][0]["gradeCompatible"] = None
        self.check(d, "incomplete-or-conflicting-incidence")
        d = fixture()
        d["requestedGauge"] = "unknown"
        self.check(d, "stop-scope-or-gauge-unresolved")

    def test_source_binding(self):
        d = fixture(); d["incidence"][0]["sourceSha256"] = "b" * 64
        with self.assertRaises(ValueError): associate(d)
        d = fixture(); d["objects"][0]["version"] = 0
        with self.assertRaises(ValueError): associate(d)
        d = fixture(); d["objects"].append(copy.deepcopy(d["objects"][0]))
        with self.assertRaises(ValueError): associate(d)


if __name__ == "__main__": unittest.main()
