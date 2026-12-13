import pathlib
import sys
import tempfile
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "tools"))
from stage_resources import GIB, check_resources, effective_memory, confirmed, bundle_bytes
from stage_candidate import source_timestamp


class StageResources(unittest.TestCase):
    def test_headroom_and_boundaries(self):
        for v in (None, "", "false", "True", "1"):
            with self.assertRaises(ValueError):
                confirmed(v)
        confirmed("true")
        check_resources(8*GIB, 12*GIB)
        for disk, memory in ((8*GIB-1,12*GIB),(8*GIB,12*GIB-1)):
            with self.assertRaises(ValueError):
                check_resources(disk,memory)

    def test_cgroup_ancestor_remaining_memory(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            parent = root / "runner"; parent.mkdir()
            child = parent / "job"; child.mkdir()
            (child/"memory.max").write_text("max")
            (parent/"memory.max").write_text(str(16*GIB))
            (parent/"memory.current").write_text(str(5*GIB))
            available = effective_memory(15*GIB, "0::/runner/job", root)
            self.assertEqual(available,11*GIB)
            with self.assertRaises(ValueError):
                check_resources(9*GIB,available)
            with self.assertRaises(ValueError):
                effective_memory(15*GIB,"0::/missing",root)

    def test_bundle_cap_includes_binding_and_rejects_nonregular(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            binding = root/"candidate-binding.json"
            binding.write_bytes(b"123")
            (root/"tile.json").write_bytes(b"4567")
            self.assertEqual(bundle_bytes(root,7),7)
            with self.assertRaisesRegex(ValueError,"cap"):
                bundle_bytes(root,6)
            (root/"link").symlink_to(binding)
            with self.assertRaisesRegex(ValueError,"nonregular"):
                bundle_bytes(root,100)
            (root/"link").unlink()
            (root/".hidden").write_bytes(b"x")
            with self.assertRaisesRegex(ValueError,"hidden"):
                bundle_bytes(root,100)

    def test_source_date(self):
        name = "india-261211.osm.pbf"
        built = "2026-12-12T12:00:00Z"
        self.assertEqual(source_timestamp(name,"2026-12-10T23:00:00Z",built),"2026-12-10T23:00:00Z")
        for ts in ("2026-12-09T23:00:00Z","2026-12-12T13:00:00Z","2026-12-11T00:00:00"):
            with self.assertRaises(ValueError):
                source_timestamp(name,ts,built)


if __name__ == "__main__":
    unittest.main()
