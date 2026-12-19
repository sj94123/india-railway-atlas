"""Offline trust-bootstrap controls; no network, data or Docker required."""
import datetime as dt
import hashlib
import lzma
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import regional_ca_bootstrap as ca

SHA = "a" * 64
NOW = dt.datetime(2026, 12, 18, tzinfo=dt.timezone.utc)


def release(origin="Ubuntu", suite="noble", expiry="Sun, 20 Dec 2026 00:00:00 +0000"):
    return (f"Origin: {origin}\nSuite: {suite}\nCodename: noble\n"
            "Date: Mon, 14 Dec 2026 00:00:00 +0000\n"
            f"Valid-Until: {expiry}\nSHA256:\n {SHA} 123 {ca.INDEX}\n").encode()


def package(size=100, filename="pool/main/c/ca-certificates/ca-certificates_1_all.deb"):
    return lzma.compress((f"Package: ca-certificates\nArchitecture: all\nVersion: 1\n"
                          f"Filename: {filename}\nSize: {size}\nSHA256: {SHA}\n\n").encode())


class TrustBootstrap(unittest.TestCase):
    def test_signed_record(self):
        self.assertEqual(ca.index_record(release(), "noble", NOW), (123, SHA))

    def test_wrong_origin_suite_and_expiry(self):
        for blob in (release(origin="Other"), release(suite="noble-updates"),
                     release(expiry="Tue, 15 Dec 2026 00:00:00 +0000")):
            with self.assertRaises(ValueError):
                ca.index_record(blob, "noble", NOW)

    def test_hash_mismatch_and_wrong_size(self):
        data = b"authenticated bytes"
        self.assertEqual(ca.verify(data, len(data), hashlib.sha256(data).hexdigest()), data)
        for size, sha in ((len(data), SHA), (1, hashlib.sha256(data).hexdigest())):
            with self.assertRaises(ValueError):
                ca.verify(data, size, sha)

    def test_oversized_missing_and_wrong_origin_ca(self):
        for blob in (package(ca.MAX_CA + 1), package(filename="https://archive.ubuntu.com/ca.deb")):
            with self.assertRaises(ValueError):
                ca.candidates(blob)
        with self.assertRaisesRegex(ValueError, "missing_ca_package"):
            ca.choose(ca.candidates(lzma.compress(b"Package: other\n")))
        self.assertEqual(len(ca.candidates(package())), 1)

    def test_redirect_and_live_path_refused_before_network(self):
        with self.assertRaisesRegex(ValueError, "snapshot_redirect_refused"):
            ca.NoRedirect().redirect_request(None, None, 302, "", {}, "https://archive.ubuntu.com/")
        fetch = ca.Fetcher(1e20)
        with patch.object(fetch.opener, "open") as request:
            with self.assertRaisesRegex(ValueError, "non_snapshot_path"):
                fetch.get("https://archive.ubuntu.com/ubuntu", 100)
            request.assert_not_called()

    def test_invalid_signature_cannot_create_build_input(self):
        import subprocess
        with tempfile.TemporaryDirectory() as root:
            context = Path(root) / "context"
            work = Path(root) / "work"
            context.mkdir()
            work.mkdir()
            with patch.object(ca.os.path, "isfile", return_value=True), \
                 patch.object(Path, "read_bytes", return_value=b"runner keyring"), \
                 patch.object(ca.Fetcher, "get", return_value=b"unsigned"), \
                 patch.object(ca, "command", side_effect=[b"install ok installed 1", b"",
                     subprocess.CalledProcessError(1, "gpgv")]):
                with self.assertRaises(subprocess.CalledProcessError):
                    ca.bootstrap(context, work, 1e20)
            self.assertFalse((context / "bootstrap").exists())

    def test_actual_install_policy_rejects_mixed_origins(self):
        import re
        import subprocess
        shell = (Path(__file__).resolve().parents[1] /
                 "tools/regional-container/install-snapshot.sh").read_text()
        scripts = re.findall(r"awk -v base=.*? '\n(.*?)' ", shell, re.S)
        self.assertEqual(len(scripts), 2)
        base = ca.BASE.rstrip("/")
        valid = " 500 " + base + " noble/main amd64 Packages\n 100 /var/lib/dpkg/status\n"
        for data, status in ((valid, 0), (valid + " 500 http://archive.ubuntu.com/ubuntu noble/main amd64 Packages\n", 1),
                             (valid + " 500 " + base + "-other noble/main amd64 Packages\n", 1),
                             (" 100 /var/lib/dpkg/status\n", 1)):
            got = subprocess.run(["awk", "-v", "base=" + base, scripts[0]],
                                 input=data, text=True, capture_output=True)
            self.assertEqual(got.returncode, status, got.stderr)
        good = "'" + base + "/pool/main/c/ca-certificates/a.deb' a.deb 100 MD5Sum:x\n"
        for data, status in ((good, 0), (good.replace(base, "https://archive.ubuntu.com/ubuntu"), 1),
                             (good + good, 1), ("", 1)):
            got = subprocess.run(["awk", "-v", "base=" + base + "/pool/",
                                  "-v", "expected=1", scripts[1]], input=data,
                                 text=True, capture_output=True)
            self.assertEqual(got.returncode, status, got.stderr)

    def test_bootstrap_failure_stops_workflow_before_build(self):
        workflow = (Path(__file__).resolve().parents[1] / ".github/workflows/browser.yml").read_text()
        step = workflow.split("- name: Prepare allowlisted source and pinned dependency image", 1)[1]
        step = step.split("- name: Network-none live controls", 1)[0]
        self.assertIn("set -euo pipefail", step)
        bootstrap = next(line for line in step.splitlines() if "python tools/regional_ca_bootstrap.py" in line)
        self.assertNotIn("||", bootstrap)
        self.assertLess(step.index(bootstrap), step.index("docker build"))


if __name__ == "__main__":
    unittest.main()
