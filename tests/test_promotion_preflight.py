import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from promotion_preflight import check_plan_binding, flat_files, names, plan, revisions, verify_overview


class PreflightTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.repo = self.root / "repo"
        self.repo.mkdir()
        self.git("init", "-q")
        self.git("config", "user.name", "fixture")
        self.git("config", "user.email", "fixture@example.invalid")
        self.old = self.repo / "data"
        self.new = self.root / "snapshot"
        self.old.mkdir()
        self.new.mkdir()
        self.write_snapshot(self.old, ["10_74", "10_75"], False)
        self.write_snapshot(self.new, ["10_75", "10_76"], True)
        self.base = self.commit("legacy")
        (self.repo / "consumer.js").write_text("candidate")
        self.candidate = self.commit("candidate")
        self.git("update-ref", "refs/remotes/origin/dev-raw-stop-incidence", self.candidate)
        self.git("update-ref", "refs/remotes/origin/main", self.base)

    def git(self, *args):
        return subprocess.check_output(["git", "-C", str(self.repo), *args]).decode().strip()

    def commit(self, msg):
        self.git("add", ".")
        self.git("commit", "-qm", msg)
        return self.git("rev-parse", "HEAD")

    def write_snapshot(self, root, cells, v2):
        m = {"cells": cells}
        if v2:
            m.update(topologySchemaVersion=2, prototype=True, fixture=False)
        for name in names(m, v2):
            (root / name).write_text(json.dumps(m if name == "manifest.json" else []))

    def test_allowlist_and_obsolete_cell(self):
        rows = {r["path"]: r for r in plan(self.repo, self.base, self.new)}
        self.assertEqual(rows["data/10_74.json"]["operation"], "remove")
        self.assertEqual(rows["data/10_75.json"]["operation"], "replace")
        self.assertEqual(rows["data/10_76.json"]["operation"], "add")
        self.assertEqual(rows["data/way-audit.json"]["operation"], "add")
        self.assertTrue(all(r["path"].startswith("data/") for r in rows.values()))
        self.assertEqual(revisions(self.repo, self.base, self.candidate, self.base), (self.candidate, []))

    def test_plan_binding_rejects_changed_bytes(self):
        operations = plan(self.repo, self.base, self.new)
        binding = {"files": {"snapshot/" + r["path"][5:]: {"sha256": r["newSha256"]}
                             for r in operations if r["newSha256"] is not None}}
        check_plan_binding(operations, binding)
        binding["files"]["snapshot/manifest.json"]["sha256"] = "0" * 64
        with self.assertRaises(ValueError):
            check_plan_binding(operations, binding)

    def test_fixture_path_and_extra_file_rejected(self):
        for cells in [[], ["../evil"], ["10_75", "10_75"]]:
            with self.assertRaises(ValueError):
                names({"cells": cells}, False)
        with self.assertRaises(ValueError):
            names({"cells": ["10_75"], "topologySchemaVersion": 2, "prototype": True, "fixture": True}, True)
        (self.new / "coverage.json").write_text("{}")
        with self.assertRaises(ValueError):
            plan(self.repo, self.base, self.new)

    def test_symlink_and_dirty_legacy_rejected(self):
        p = self.new / "10_75.json"
        p.unlink()
        p.symlink_to(self.old / "10_75.json")
        with self.assertRaises(ValueError):
            flat_files(self.new, names(json.loads((self.new / "manifest.json").read_text()), True))
        p.unlink()
        p.write_text("[]")
        (self.old / "10_75.json").write_text("[1]")
        with self.assertRaises(ValueError):
            plan(self.repo, self.base, self.new)

    def test_main_drift(self):
        self.git("checkout", "-q", "--detach", self.base)
        (self.repo / "README.md").write_text("unrelated")
        docs = self.commit("docs")
        self.git("update-ref", "refs/remotes/origin/main", docs)
        self.git("checkout", "-q", "--detach", self.candidate)
        self.assertEqual(revisions(self.repo, self.base, self.candidate, docs)[1], ["README.md"])
        self.git("checkout", "-q", "--detach", docs)
        (self.repo / "consumer.js").write_text("other writer")
        protected = self.commit("protected")
        self.git("update-ref", "refs/remotes/origin/main", protected)
        self.git("checkout", "-q", "--detach", self.candidate)
        with self.assertRaises(ValueError):
            revisions(self.repo, self.base, self.candidate, protected)
        with self.assertRaises(ValueError):
            revisions(self.repo, self.base, self.candidate, docs)

    def test_overview_conflict_and_mismatch(self):
        row = {"id": 1, "run": 0, "geometry": []}
        (self.new / "10_75.json").write_text(json.dumps([row]))
        (self.new / "10_76.json").write_text(json.dumps([row]))
        verify_overview(self.new, lambda records: [])
        with self.assertRaises(ValueError):
            verify_overview(self.new, lambda records: [1])
        row["geometry"] = [1]
        (self.new / "10_76.json").write_text(json.dumps([row]))
        with self.assertRaises(ValueError):
            verify_overview(self.new, lambda records: [])


if __name__ == "__main__":
    unittest.main()
