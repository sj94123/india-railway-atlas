"""Exercise the release verifier with controlled, offline deployment states."""
import unittest
from verify_deployed_tiles import digest, verify

class ReleaseVerifierTest(unittest.TestCase):
    def setUp(self):
        self.data = {"manifest.json": b"release", "20_75.json": b"tile", "stations.json": b"stations"}
        self.expected = {k: digest(v) for k, v in self.data.items()}

    def test_matching_release(self):
        self.assertEqual(verify(self.expected, self.data.__getitem__, 0), self.expected)

    def test_wait_for_manifest_then_verify(self):
        calls = []
        def fetch(name):
            calls.append(name)
            return b"old" if len(calls) == 1 else self.data[name]
        self.assertEqual(verify(self.expected, fetch, 10, clock=lambda: 0, sleep=lambda _: None), self.expected)

    def test_manifest_not_ready(self):
        calls = []
        def fetch(name):
            calls.append(name)
            return b"old"
        with self.assertRaisesRegex(RuntimeError, "not ready"):
            verify(self.expected, fetch, 0)
        self.assertEqual(calls, ["manifest.json"])

    def test_corrupt_tile_after_manifest(self):
        def fetch(name):
            return b"wrong tile" if name.endswith("_75.json") else self.data[name]
        with self.assertRaisesRegex(RuntimeError, "failed integrity"):
            verify(self.expected, fetch, 0)

    def test_deployment_changed_mid_check(self):
        count = 0
        def fetch(name):
            nonlocal count
            if name == "manifest.json":
                count += 1
                return b"old" if count > 1 else self.data[name]
            return self.data[name]
        with self.assertRaisesRegex(RuntimeError, "manifest changed"):
            verify(self.expected, fetch, 0)

    def test_manifest_changes_after_successful_file_reads(self):
        count = 0
        def fetch(name):
            nonlocal count
            if name == "manifest.json":
                count += 1
                if count == 3:
                    return b"new release"
            return self.data[name]
        with self.assertRaisesRegex(RuntimeError, "manifest changed"):
            verify(self.expected, fetch, 0)

if __name__ == "__main__":
    unittest.main()
