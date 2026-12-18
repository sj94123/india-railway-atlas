"""Real synthetic PBF adapter/filter regression only; never reads regional data."""
import hashlib
import json
import pathlib
import resource
import subprocess
import sys
import tempfile
import time
import unittest

import osmium

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "tools")]
from filter_railway import filter_candidate, sha256
from regional_scanner_91 import CASES, osmium_reader, report

STAMP = "2020-01-02T03:04:05Z"
SEED = CASES["INDB"]


class Oracle(osmium.SimpleHandler):
    """Independent raw ordered-ref oracle; no scanner imports for collection."""
    def __init__(self):
        super().__init__()
        self.ways = {}
        self.areas = {}
        self.nodes = set()

    def node(self, obj):
        self.nodes.add(obj.id)

    def way(self, obj):
        self.ways[obj.id] = (obj.version, dict(obj.tags), [n.ref for n in obj.nodes])

    def relation(self, obj):
        self.areas[obj.id] = [(m.type, m.ref, m.role) for m in obj.members]

    @classmethod
    def scan(cls, path):
        result = cls()
        result.apply_file(str(path))
        return result

    def direct(self):
        return sorted((wid, i) for wid, (_, _, refs) in self.ways.items()
                      for i, nid in enumerate(refs) if nid == SEED)


class RealFixture(unittest.TestCase):
    def test_real_filter_adapter_and_ordered_incidence(self):
        start = time.monotonic()
        with tempfile.TemporaryDirectory(prefix="regional-fixture-93-") as tmp:
            root = pathlib.Path(tmp)
            original, raw, filtered, evidence = [root / name for name in
                ("original.osm.pbf", "source.osm.pbf", "filtered.osm.pbf", "evidence.json")]
            with osmium.SimpleWriter(str(original)) as writer:
                nodes = {1: {}, 2: {"railway": "stop", "railway:ref": "INDB"},
                         3: {}, 4: {}, 5: {}, 6: {"railway": "halt", "ref": "INDB"},
                         SEED: {"railway": "station", "railway:ref": "INDM"}}
                for nid, tags in sorted(nodes.items()):
                    writer.add_node(osmium.osm.mutable.Node(id=nid, version=3,
                        location=(77.0, 22.0), tags=tags))
                ways = {101: ({"railway": "rail"}, [1, SEED, 2, SEED, 3]),
                        102: ({"highway": "residential"}, [SEED, 4]),
                        103: ({"highway": "service"}, [SEED, 5]),
                        104: ({"railway": "rail"}, [6, 3]),
                        SEED: ({"railway": "rail"}, [2, 3])}
                for wid, (tags, refs) in sorted(ways.items()):
                    writer.add_way(osmium.osm.mutable.Way(id=wid, version=2,
                        nodes=refs, tags=tags))
                for rid, members in [
                    (201, [("n", SEED, ""), ("n", 2, "stop"), ("w", 102, "platform"),
                           ("w", SEED, "platform")]),
                    (202, [("n", 2, "stop"), ("n", 999, "platform")]),
                    (203, [("r", 201, "")]),
                ]:
                    writer.add_relation(osmium.osm.mutable.Relation(id=rid, version=4,
                        tags={"type": "public_transport", "public_transport": "stop_area"},
                        members=members))
            subprocess.run(["osmium", "cat", str(original), "-o", str(raw),
                            "--output-header=osmosis_replication_timestamp=" + STAMP], check=True)
            original_sha = sha256(raw)
            binding = filter_candidate(raw, filtered, evidence, original_sha, fixture=True)
            self.assertEqual(binding["policy"]["version"], 3)
            self.assertEqual(binding["upstream"]["replicationTimestamp"], STAMP)
            self.assertEqual(binding["upstream"]["sha256"], original_sha)
            self.assertEqual(binding["filtered"]["sha256"], sha256(filtered))
            self.assertEqual(binding["upstream"]["bytes"], raw.stat().st_size)
            self.assertEqual(binding["filtered"]["bytes"], filtered.stat().st_size)
            before, after = Oracle.scan(raw), Oracle.scan(filtered)
            self.assertEqual(before.direct(), [(101, 1), (101, 3), (102, 0), (103, 0)])
            self.assertEqual(after.direct(), [(101, 1), (101, 3), (102, 0)])
            self.assertEqual(set(before.ways) - set(after.ways), {103})
            self.assertEqual(before.areas, after.areas)
            self.assertIn(SEED, after.nodes)
            self.assertIn(SEED, after.ways)
            self.assertNotIn(999, before.nodes)
            # Independently inspect exact typed objects and ordered refs from real adapter.
            reader = osmium_reader(raw)
            typed = {row["key"]: row for row in reader("ids", {("n", SEED), ("w", SEED), ("r", 202)})}
            self.assertEqual(set(typed), {("n", SEED), ("w", SEED), ("r", 202)})
            self.assertEqual(typed[("w", SEED)]["refs"], [("n", 2), ("n", 3)])
            self.assertEqual(typed[("r", 202)]["refs"], before.areas[202])
            data = report(reader, osmium_reader(filtered), start + 45)
            row = data["cases"]["INDB"]
            self.assertTrue(row["seedPresent"])
            self.assertTrue(row["seedFilteredPresent"])
            self.assertTrue(row["seedStationLike"])
            self.assertTrue(row["seedLocationPresent"])
            self.assertFalse(row["seedExactCode"])
            self.assertEqual(row["rawParentAreas"], [("r", 201), ("r", 202), ("r", 203)])
            self.assertEqual(row["rawParentAreas"], row["filteredParentAreas"])
            self.assertEqual(row["rawParentAreaLoss"], 0)
            self.assertEqual(row["rawMissingDependencies"], 1)
            self.assertEqual(row["filteredMissingDependencies"], 1)
            self.assertEqual(row["changedSharedDependencies"], 0)
            self.assertEqual(row["rawDirectOccurrences"], len(before.direct()))
            self.assertEqual(row["rawIncidenceCounts"]["directAllWay"], 4)
            self.assertEqual(row["rawIncidenceCounts"]["directAcquisition"], 2)
            self.assertEqual(row["rawIncidenceCounts"]["directOutsideAcquisition"], 2)
            self.assertEqual(row["filteredIncidenceCounts"]["directAllWay"], 3)
            self.assertEqual(row["filteredIncidenceCounts"]["directAcquisition"], 2)
            self.assertEqual(row["filteredIncidenceCounts"]["directOutsideAcquisition"], 1)
            self.assertEqual(row["rawCodeOnlyOccurrences"], 1)
            self.assertEqual(row["status"], "unknown-not-routing-evidence")
            self.assertEqual(data["qualifiedCases"], 0)
            self.assertEqual(data["automaticRoutingCredit"], 0)
            self.assertFalse(data["officialVerification"])
            self.assertEqual(len(data["outsideNotTested"]), 9)
            self.assertEqual(sha256(raw), original_sha)
            self.assertEqual(sha256(filtered), binding["filtered"]["sha256"])
            print("REGIONAL_FIXTURE_93 " + json.dumps({
                "synthetic": True, "qualifiedCases": 0, "automaticRoutingCredit": 0,
                "sourceSha256": original_sha, "filteredSha256": sha256(filtered),
                "sourceBytes": raw.stat().st_size, "filteredBytes": filtered.stat().st_size,
                "replicationTimestamp": STAMP, "policySha256": binding["policySha256"],
                "rawDirect": before.direct(), "filteredDirect": after.direct(),
                "rawCounts": row["rawIncidenceCounts"], "filteredCounts": row["filteredIncidenceCounts"],
                "elapsedSeconds": round(time.monotonic() - start, 3),
                "processPeakRssKiB": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
                "childrenPeakRssKiB": resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss
            }, sort_keys=True), flush=True)


if __name__ == "__main__":
    unittest.main()
