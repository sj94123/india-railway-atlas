import hashlib
import json
import pathlib
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from stage_resources import authorize_validation
from ephemeral_stage_report import emit, prepare, NAMES, LIMIT

ENV = {"STAGE_HANDOFF_MODE": "ephemeral", "FREE_STORAGE_CONFIRMED": "false",
       "EPHEMERAL_REVIEW_CONFIRMED": "true", "GITHUB_SHA": "a"*40,
       "GITHUB_RUN_ID": "123", "GITHUB_RUN_ATTEMPT": "1"}


class EphemeralStage(unittest.TestCase):
    def test_separate_gate(self):
        authorize_validation(ENV)
        authorize_validation({"FREE_STORAGE_CONFIRMED": "true"})
        for changes in ({"FREE_STORAGE_CONFIRMED": "true"},
                        {"EPHEMERAL_REVIEW_CONFIRMED": "false"},
                        {"STAGE_HANDOFF_MODE": "unknown"}):
            with self.assertRaises(ValueError):
                authorize_validation({**ENV, **changes})
        with self.assertRaises(ValueError):
            authorize_validation({"FREE_STORAGE_CONFIRMED": "false"})

    def fixture(self, root, payload="ok"):
        report = {"candidateCommit": ENV["GITHUB_SHA"], "bindingSha256": "b"*64,
                  "status": payload}
        index = {**report, "runId": 123, "runAttempt": 1, "files": {}}
        index["status"] = "review-required-not-accepted"
        for name in NAMES[1:]:
            raw = json.dumps(report).encode()
            (root/name).write_bytes(raw)
            index["files"][name] = {"bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}
        (root/NAMES[0]).write_text(json.dumps(index))

    def test_log_binding_and_chunks(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            self.fixture(root, "x"*5000)
            lines = []
            emit(root, ENV, lines.append)
            for name, (_, _, compact) in prepare(root, ENV).items():
                prefix = f"EVIDENCE_CHUNK {name} "
                chunks = [line.split(" ", 3)[3] for line in lines if line.startswith(prefix)]
                self.assertEqual("".join(chunks).encode(), compact)
            with self.assertRaises(ValueError):
                prepare(root, {**ENV, "GITHUB_RUN_ATTEMPT": "2"})
            (root/NAMES[1]).write_text("{}")
            with self.assertRaises(ValueError):
                prepare(root, ENV)

    def test_log_cap_fails_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            self.fixture(root, "x"*LIMIT)
            lines = []
            with self.assertRaises(ValueError):
                emit(root, ENV, lines.append)
            self.assertEqual(lines, [])

    def test_no_upload_workflow_and_exact_branch(self):
        workflow = (ROOT/".github/workflows/browser.yml").read_text()
        self.assertNotIn("actions/upload-artifact", workflow)
        self.assertNotIn("actions/cache", workflow)
        self.assertIn("inputs.mode == 'ephemeral'", workflow)
        self.assertIn("refs/heads/dev-fresh-ephemeral-87", workflow)
        self.assertIn("inputs.free_storage_confirmed == false", workflow)
        self.assertIn("inputs.ephemeral_review_confirmed == true", workflow)
        self.assertIn(".run_attempt == 1", workflow)
        self.assertIn("tools/stage_review_evidence.py finalize", workflow)
        self.assertIn("tools/ephemeral_stage_report.py", workflow)
        self.assertIn('test "$FRESH_BROWSER_STATUS" = 0', workflow)


if __name__ == "__main__":
    unittest.main()
