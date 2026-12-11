"""Exercise the release verifier with controlled, offline deployment states."""
import unittest
from verify_deployed_tiles import APP_PREFIX, LocalAssets, digest, verify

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

    def test_same_manifest_old_app_is_not_ready(self):
        key = APP_PREFIX + "index.html"
        self.expected[key] = digest(b"new app")
        self.data[key] = b"old app"
        with self.assertRaisesRegex(RuntimeError, "app not ready"):
            verify(self.expected, self.data.__getitem__, 0)

    def test_same_manifest_waits_for_new_app(self):
        key = APP_PREFIX + "index.html"
        self.expected[key] = digest(b"new app")
        self.data[key] = b"new app"
        count = 0
        def fetch(name):
            nonlocal count
            if name == key:
                count += 1
                if count == 1:
                    return b"old app"
            return self.data[name]
        self.assertEqual(verify(self.expected, fetch, 10, clock=lambda: 0,
                                sleep=lambda _: None), self.expected)
        self.assertGreaterEqual(count, 4)

    def test_app_changes_after_file_reads(self):
        key = APP_PREFIX + "index.html"
        self.data[key] = b"app"
        self.expected[key] = digest(self.data[key])
        count = 0
        def fetch(name):
            nonlocal count
            if name == key:
                count += 1
                if count >= 3:
                    return b"other app"
            return self.data[name]
        with self.assertRaisesRegex(RuntimeError, "app changed"):
            verify(self.expected, fetch, 0)

    def test_local_asset_discovery(self):
        parser = LocalAssets()
        parser.feed('<script src="/js/main.js?v=1"></script>'
                    '<link rel="stylesheet" href="style.css">'
                    '<link rel="modulepreload" href="chunk.mjs">'
                    '<script src="https://example.org/lib.js"></script>'
                    '<link rel="icon" href="favicon.ico">')
        self.assertEqual(parser.paths, {"js/main.js", "style.css", "chunk.mjs"})

if __name__ == "__main__":
    unittest.main()
