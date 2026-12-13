"""Exercise the real osmium executable against a tiny unfiltered synthetic PBF."""
import hashlib
import json
import pathlib
import subprocess
import sys
import tempfile
import unittest

import osmium

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from filter_railway import filter_candidate, sha256


class Capture(osmium.SimpleHandler):
    def __init__(self):
        super().__init__()
        self.nodes = set()
        self.ways = {}

    def node(self, node):
        self.nodes.add(node.id)

    def way(self, way):
        self.ways[way.id] = (dict(way.tags), [n.ref for n in way.nodes])


class FilterRailway(unittest.TestCase):
    def test_real_filter_and_provenance(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            original, source, output, evidence = [root / name for name in
                ("original.osm.pbf", "source.osm.pbf", "rail.osm.pbf", "evidence.json")]
            with osmium.SimpleWriter(str(original)) as writer:
                for nid in range(1, 15):
                    tags = {"railway": "halt", "name": "Fixture halt"} if nid == 13 else {}
                    writer.add_node(osmium.osm.mutable.Node(id=nid,
                        location=(77.0 + nid * .001, 22.0), tags=tags))
                for wid, key, nodes in [
                    (101, "railway", [1, 2]),
                    (102, "construction:railway", [3, 4]),
                    (103, "proposed:railway", [5, 6]),
                    (104, "disused:railway", [7, 8]),
                    (105, "abandoned:railway", [9, 10]),
                    (106, "highway", [11, 12]),
                    (107, "abandoned:railway", [9, 10]),
                ]:
                    writer.add_way(osmium.osm.mutable.Way(id=wid, nodes=nodes,
                        tags={key: "ferry" if wid == 107 else ("rail" if key != "highway" else "residential")}))
            timestamp = "2020-01-02T03:04:05Z"
            subprocess.run(["osmium", "cat", str(original), "-o", str(source),
                            "--output-header=osmosis_replication_timestamp=" + timestamp],
                           check=True)
            digest = hashlib.sha256(source.read_bytes()).hexdigest()
            # Incorrect pinned upstream bytes must fail before any output exists.
            with self.assertRaisesRegex(ValueError, "pinned input"):
                filter_candidate(source, output, evidence, "0" * 64, fixture=True)
            self.assertFalse(output.exists())
            self.assertFalse(evidence.exists())
            report = filter_candidate(source, output, evidence, digest, fixture=True)
            captured = Capture()
            captured.apply_file(str(output))
            self.assertEqual(set(captured.ways), {101, 102, 103, 104, 105, 107})
            self.assertEqual(captured.nodes, set(range(1, 11)) | {13})
            self.assertEqual(captured.ways[104], ({"disused:railway": "rail"}, [7, 8]))
            self.assertEqual(captured.ways[105], ({"abandoned:railway": "rail"}, [9, 10]))
            self.assertTrue(report["fixture"])
            self.assertIsNone(report["upstream"]["url"])
            self.assertEqual(report["upstream"]["replicationTimestamp"], timestamp)
            self.assertEqual(report["upstream"]["sha256"], digest)
            self.assertEqual(report["filtered"]["sha256"], hashlib.sha256(output.read_bytes()).hexdigest())
            self.assertEqual(report["filtered"]["bytes"], output.stat().st_size)
            self.assertIn("w/disused:railway", report["filter"]["command"])
            self.assertIn("w/abandoned:railway", report["filter"]["command"])
            self.assertTrue(report["policy"]["includeReferencedObjects"])
            self.assertEqual(report["policy"]["role"],"broad-acquisition")
            self.assertEqual(report["policy"]["eligibleOutputPolicyVersion"],2)
            self.assertEqual(captured.ways[107], ({"abandoned:railway":"ferry"}, [9,10]))
            self.assertTrue(report["filter"]["osmiumVersion"])
            self.assertEqual(json.loads(evidence.read_text()), report)
            with self.assertRaisesRegex(ValueError, "outputs must not exist"):
                filter_candidate(source, output, evidence, digest, fixture=True)
            self.assertEqual(sha256(output), report["filtered"]["sha256"])


if __name__ == "__main__":
    unittest.main()
