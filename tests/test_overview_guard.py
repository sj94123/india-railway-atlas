"""The legacy overview command must not replace versioned snapshot data."""
import json
import pathlib
import subprocess
import sys
import tempfile
import unittest

SCRIPT = pathlib.Path(__file__).resolve().parents[1] / "tools" / "overview.py"

class OverviewGuard(unittest.TestCase):
    def test_reject_versioned_before_reading_tiles_or_writing(self):
        for version in (2, 3):
            with self.subTest(version=version), tempfile.TemporaryDirectory() as tmp:
                root = pathlib.Path(tmp) / "data"
                root.mkdir()
                manifest = root / "manifest.json"
                manifest.write_text(json.dumps({"topologySchemaVersion": version, "cells": ["missing"]}))
                target = root / "overview.json"
                before = b'[{"geometry":[[1,2],[3,4]],"tags":{"disused":"yes"},"run":3}]'
                target.write_bytes(before)
                result = subprocess.run([sys.executable, str(SCRIPT)], cwd=tmp, capture_output=True, text=True)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("Legacy overview builder refuses non-legacy topology", result.stderr)
                self.assertEqual(target.read_bytes(), before)

if __name__ == "__main__":
    unittest.main()
