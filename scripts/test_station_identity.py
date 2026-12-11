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

    def test_actual_snapshot(self):
        data = pathlib.Path("data")
        load = lambda n: json.loads((data / n).read_text())
        raw = load("stations.json")
        legacy = load("station-audit.json")
        report = audit(raw, legacy, load("manifest.json"))
        self.assertEqual(sum(report["scope_counts"].values()), len(raw))
        self.assertEqual(set(report["legacy_ambiguity_groups"]), set(legacy["ambiguous_codes"]))
        self.assertEqual(sum(report["legacy_ambiguity_counts"].values()), len(legacy["ambiguous_codes"]))
        rows = {str(s["id"]): s for s in report["records"]}
        for id_ in ("12150235775", "1495316536"):
            self.assertIsNone(rows[id_]["code_candidate"])
        for code, expected in (("RN", {"ir", "metro"}), ("STC", {"suburban", "metro"})):
            group = report["legacy_ambiguity_groups"][code]
            self.assertEqual(group["status"], "still_ambiguous")
            self.assertTrue(expected.issubset({s["scope"] for s in group["members"]}))
        nad = rows["osm-way-1363299986"]
        self.assertEqual(nad["code_candidate"], "NAD")
        self.assertEqual(nad["scope"], "ir")
        self.assertEqual(nad["osm_type"], "way")
        self.assertEqual(rows["99902837"]["scope"], "cross_border_network")
        self.assertEqual(rows["399602847"]["scope"], "cross_border_network")
        self.assertEqual(rows["353854806"]["scope"], "unknown")

if __name__ == "__main__":
    unittest.main()
