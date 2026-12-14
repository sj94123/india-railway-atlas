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


    def test_stop_area_raw_parity_and_old_omission(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            original, source, old, output, evidence = [root / name for name in
                ("original.osm.pbf", "source.osm.pbf", "old.osm.pbf",
                 "new.osm.pbf", "evidence.json")]
            with osmium.SimpleWriter(str(original)) as writer:
                for nid, tags in [
                    (1, {"public_transport": "stop_position", "train": "yes"}),
                    (2, {"public_transport": "platform", "bus": "yes"}),
                    (3, {"public_transport": "stop_position", "subway": "yes"}),
                    (4, {"railway": "station", "name": "Generic station"}),
                    (5, {}),
                ]:
                    writer.add_node(osmium.osm.mutable.Node(
                        id=nid, version=3, location=(77 + nid * .001, 22), tags=tags))
                # The same numeric ID as a node is a distinct typed member.
                writer.add_way(osmium.osm.mutable.Way(id=1, version=2,
                    nodes=[4, 5], tags={"public_transport": "platform"}))
                for rid, version, tags, members in [
                    (201, 4, {"type": "public_transport", "public_transport": "stop_area"},
                     [("n", 1, "stop_entry_only"), ("w", 1, "platform"), ("n", 4, "")]),
                    (202, 5, {"type": "public_transport", "public_transport": "stop_area"},
                     [("n", 2, "platform"), ("n", 3, "stop_exit_only")]),
                    (203, 6, {"type": "public_transport", "public_transport": "stop_area"},
                     [("n", 2, "platform"), ("n", 1, "stop"), ("n", 999, "platform")]),
                    (204, 1, {"type": "multipolygon", "public_transport": "stop_area"},
                     [("n", 4, "")]),
                    (205, 2, {"type": "public_transport", "public_transport": "stop_area"},
                     [("r", 201, ""), ("n", 5, "")]),
                ]:
                    writer.add_relation(osmium.osm.mutable.Relation(
                        id=rid, version=version, tags=tags, members=members))
            subprocess.run(["osmium", "cat", str(original), "-o", str(source),
                            "--output-header=osmosis_replication_timestamp=2020-01-02T03:04:05Z"],
                           check=True)
            # Literal previous acquisition expressions, not the new policy constant.
            subprocess.run(["osmium", "tags-filter", str(source),
                "w/railway=rail,narrow_gauge,construction,proposed,disused,abandoned",
                "w/construction:railway", "w/proposed:railway", "w/disused:railway",
                "w/abandoned:railway", "nwr/railway=station,halt", "-o", str(old)],
                check=True)

            # Separate SimpleHandler oracle: independent of production FileProcessor.
            class Oracle(osmium.SimpleHandler):
                def __init__(self):
                    super().__init__()
                    self.relations, self.members = {}, {}
                def node(self, obj):
                    self.members[("n", obj.id)] = (obj.version, dict(obj.tags))
                def way(self, obj):
                    self.members[("w", obj.id)] = (obj.version, dict(obj.tags))
                def relation(self, obj):
                    self.members[("r", obj.id)] = (obj.version, dict(obj.tags))
                    if obj.tags.get("public_transport") == "stop_area":
                        self.relations[obj.id] = (obj.version, dict(obj.tags),
                            [(m.type, m.ref, m.role) for m in obj.members])
            def scan(path):
                capture = Oracle()
                capture.apply_file(str(path))
                return capture
            raw, previous = scan(source), scan(old)
            self.assertEqual(set(raw.relations), {201, 202, 203, 204, 205})
            self.assertEqual(previous.relations, {})
            report = filter_candidate(source, output, evidence, sha256(source), fixture=True)
            actual = scan(output)
            self.assertEqual(actual.relations, raw.relations)
            audit = report["stopAreaInventory"]
            self.assertEqual(report["policy"]["version"], 3)
            self.assertEqual(audit["rawRelationCount"], 5)
            self.assertEqual(audit["filteredRelationCount"], 5)
            self.assertEqual(audit["rawTypedMemberCount"], 7)
            self.assertEqual(audit["filteredTypedMemberCount"], 7)
            self.assertEqual(audit["invalidRelationTypeCount"], 1)
            self.assertEqual(audit["relationsWithMissingSourceMembers"], 1)
            self.assertEqual(audit["coverageCategories"], {
                "train-only-signal": 1, "multi-mode-signal": 2,
                "other-mode-signal": 0, "unknown-mode": 2})
            for relation in audit["relations"]:
                self.assertEqual((relation["version"], relation["tags"],
                    [(m["type"], m["id"], m["role"]) for m in relation["members"]]),
                    raw.relations[relation["id"]])
            for key, row in audit["memberInventory"].items():
                typed = (row["type"], row["id"])
                self.assertEqual(key, typed[0] + str(typed[1]))
                self.assertEqual((row["version"], row["tags"]), raw.members[typed])
                self.assertEqual(actual.members[typed], raw.members[typed])
            summaries = {row["id"]: row for row in audit["relationSummaries"]}
            self.assertEqual(summaries[203]["missingFromSource"],
                             [{"index": 2, "type": "n", "id": 999, "role": "platform"}])
            self.assertEqual(summaries[202]["modeSignals"], ["bus", "subway"])
            self.assertFalse(summaries[204]["validRelationType"])
            # Omission and member mutation must fail even when IDs still match.
            from filter_railway import audit_stop_areas, reconcile_stop_areas, stop_areas, referenced_members
            with self.assertRaisesRegex(ValueError, "relation inventory mismatch"):
                audit_stop_areas(source, old)
            relations = stop_areas(source)
            members = referenced_members(source, relations)
            changed = dict(members)
            changed["n1"] = {**members["n1"], "version": 99}
            with self.assertRaisesRegex(ValueError, "typed member inventory mismatch"):
                reconcile_stop_areas(relations, relations, members, changed)
            changed = dict(members)
            del changed["w1"]
            with self.assertRaisesRegex(ValueError, "typed member inventory mismatch"):
                reconcile_stop_areas(relations, relations, members, changed)


if __name__ == "__main__":
    unittest.main()
