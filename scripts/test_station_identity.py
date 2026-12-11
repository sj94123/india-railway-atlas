"""Tests of conservative station scope and reference interpretation."""
import json
import pathlib
import unittest
from station_identity import identity, audit

def station(tags):
    return {"id": 1, "lat": 20, "lon": 75, "osm_type": "node", "tags": tags}

class IdentityTest(unittest.TestCase):
    def test_hojai_stop_refs(self):
        for ref in ("1", "2", "P1"):
            r = identity(station({"name": "Hojai", "network": "IR", "operator": "NFR",
                                  "public_transport": "stop_position", "ref": ref}))
            self.assertEqual(r["scope"], "ir")
            self.assertIsNone(r["code_candidate"])
            self.assertEqual(r["code_status"], "stop_or_platform_ref")

    def test_stc_and_rn_distinct(self):
        for code, ir_name, metro_name, network in (
            ("STC", "Santa Cruz", "Sir Theagaraya College", "Chennai Metro"),
            ("RN", "Ratnagiri", "Ramesh Nagar", "Delhi Metro")):
            a = identity(station({"name": ir_name, "ref": code, "operator": "WR",
                                  "network": "Mumbai Suburban Railway" if code == "STC" else "IR"}))
            b = identity(station({"name": metro_name, "ref": code, "network": network, "station": "subway"}))
            self.assertEqual(a["code_candidate"], b["code_candidate"])
            self.assertEqual(a["scope"], "suburban" if code == "STC" else "ir")
            self.assertEqual(b["scope"], "metro")

    def test_foreign_network_not_jurisdiction(self):
        for operator in ("Ministry_of_Railways_(Pakistan)", "বাংলাদেশ রেলওয়ে"):
            r = identity(station({"operator": operator, "name:en": "Station"}))
            self.assertEqual(r["scope"], "cross_border_network")
            self.assertEqual(r["jurisdiction"], "unverified")
            self.assertEqual(r["name_status"], "english_only")
        self.assertEqual(identity(station({"name": "Khokhrapar"}))["scope"], "unknown")

    def test_conflicting_scope_not_guessed(self):
        r = identity(station({"network": "IR", "station": "subway", "ref": "ABC"}))
        self.assertEqual(r["scope"], "unknown")
        self.assertTrue(r["scope_conflict"])
        self.assertEqual(r["code_status"], "generic_unverified_candidate")

    def test_reference_evidence_and_conflicts(self):
        for explicit, generic, expected in (("ABC", "XYZ", ["ABC", "XYZ"]),
                                             ("??", "XYZ", ["XYZ"]),
                                             ("ABC", "1", ["ABC"])):
            r = identity(station({"railway:ref": explicit, "ref": generic}))
            self.assertEqual(r["code_candidates"], expected)
            self.assertTrue(r["ref_conflict"])
            self.assertTrue(r["requires_ref_review"])
            self.assertEqual(r["code_status"], "conflicting_refs")
            self.assertEqual([e["raw"] for e in r["ref_evidence"]], [explicit, generic])
            self.assertFalse(r["code_verified"])
        r = identity(station({}))
        self.assertEqual((r["code_status"], r["code_candidates"], r["ref_evidence"]), ("missing", [], []))
        r = identity(station({"public_transport": "platform", "railway:ref": "ABC", "ref": "P1"}))
        self.assertEqual(r["code_candidates"], ["ABC"])
        self.assertEqual(r["code_source"], "railway:ref")
        self.assertTrue(r["requires_ref_review"])
        self.assertEqual(r["ref_evidence"][1]["disposition"], "review_stop_or_platform")
        r = identity(station({"railway:ref": "AB-C"}))
        self.assertEqual(r["ref_evidence"][0]["disposition"], "review_unusual_format")
        self.assertTrue(r["requires_ref_review"])
        self.assertEqual(r["raw_railway_ref"], "AB-C")

    def test_fixed_nad_and_overlap(self):
        raw = station({"name:en": "Nagda Junction", "railway:ref": "NAD", "network": "IR"})
        raw.update(id="osm-way-1363299986", osm_type="way")
        r = identity(raw)
        self.assertEqual((r["code_candidate"], r["scope"], r["osm_type"], r["name_status"]),
                         ("NAD", "ir", "way", "english_only"))
        r = identity(station({"network": "Mumbai Suburban Railway", "operator": "WR"}))
        self.assertEqual(r["scope_labels"], ["ir", "suburban"])
        self.assertFalse(r["scope_conflict"])

    def test_new_collision_from_alternate_reference(self):
        a = station({"railway:ref": "AAA", "ref": "BBB"})
        b = station({"railway:ref": "BBB"})
        b["id"] = 2
        report = audit([a, b], {"final_records": 2, "ambiguous_codes": {}},
                       {"stations": 2, "generated": "fixture"})
        self.assertEqual(report["new_candidate_collision_codes"], ["BBB"])
        self.assertEqual({r["id"] for r in report["candidate_collision_groups"]["BBB"]}, {1, 2})

    def test_actual_snapshot_invariants(self):
        data = pathlib.Path("data")
        load = lambda n: json.loads((data / n).read_text())
        raw = load("stations.json")
        legacy = load("station-audit.json")
        manifest = load("manifest.json")
        report = audit(raw, legacy, manifest)
        self.assertEqual(sum(report["scope_counts"].values()), len(raw))
        self.assertEqual(set(report["legacy_ambiguity_groups"]), set(legacy["ambiguous_codes"]))
        self.assertEqual(sum(report["legacy_ambiguity_counts"].values()), len(legacy["ambiguous_codes"]))
        self.assertEqual(sum(report["name_status_counts"].values()), len(raw))
        self.assertEqual(sum(report["code_status_counts"].values()), len(raw))
        for original, row in zip(raw, report["records"]):
            self.assertEqual(row["id"], original["id"])
            self.assertEqual(row["raw_ref"], original["tags"].get("ref"))
            self.assertEqual(row["raw_railway_ref"], original["tags"].get("railway:ref"))
            self.assertFalse(row["code_verified"])
        groups = {}
        for row in report["records"]:
            for code in row["code_candidates"]:
                groups.setdefault(code, set()).add(row["id"])
        self.assertEqual({c: {r["id"] for r in members} for c, members in report["candidate_collision_groups"].items()},
                         {c: ids for c, ids in groups.items() if len(ids) > 1})

if __name__ == "__main__":
    unittest.main()
