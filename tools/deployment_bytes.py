"""Read-only static deployment byte audit; no publication or browser verdict.
Usage: python tools/deployment_bytes.py https://<immutable-vercel-host> <reviewed-checkout> <reviewed-data-dir> [--full]
Default: core assets and six deterministic tiles. Full scan must be explicitly authorized.
"""
import argparse
import hashlib
import json
from pathlib import Path
import re
import time
import urllib.request
import unittest
import tempfile

CAP = 200 * 1024**2
TILE = re.compile(r"[0-9]+_[0-9]+\.json")
CORE = ("manifest.json", "stations.json", "overview.json")

def require(ok, message):
    if not ok:
        raise ValueError(message)

def inventory(checkout, data, full=False):
    checkout, data = Path(checkout), Path(data)
    require(data.is_dir() and not data.is_symlink(), "invalid reviewed data directory")
    files = list(data.iterdir())
    require(all(p.is_file() and not p.is_symlink() for p in files), "nonregular data entry")
    names = {p.name for p in files}
    require(set(CORE) <= names, "reviewed core data missing")
    tiles = sorted(n for n in names if TILE.fullmatch(n))
    require(bool(tiles), "reviewed tiles missing")
    require(names <= set(CORE) | set(tiles) | {"station-audit.json", "way-audit.json"},
            "unexpected data entry")
    picked = tiles if full else sorted({tiles[i*(len(tiles)-1)//5] for i in range(6)})
    selected = [("index.html", checkout/"index.html"), ("topology.js", checkout/"topology.js")]
    selected += [("data/"+n, data/n) for n in sorted(names-set(tiles)) + picked]
    require(all(p.is_file() and not p.is_symlink() for _, p in selected), "missing asset")
    require(sum(p.stat().st_size for _, p in selected) <= CAP, "local byte cap exceeded")
    return selected, len(tiles)

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None

def retrieve(url, size):
    request = urllib.request.Request(url, headers={"Accept-Encoding": "identity", "Cache-Control": "no-cache"})
    with urllib.request.build_opener(NoRedirect()).open(request, timeout=20) as response:
        require(response.status == 200 and response.geturl() == url, "unexpected response origin/status")
        require(response.headers.get("Content-Encoding", "identity").lower() == "identity", "encoded response")
        return response.read(size+1)

def audit(origin, checkout, data, full=False, fetch=retrieve):
    require(re.fullmatch(r"https://[a-z0-9-]+\.vercel\.app", origin), "exact Vercel HTTPS origin required")
    selected, total_tiles = inventory(checkout, data, full)
    rows = []
    for name, path in selected:
        expected = path.read_bytes()
        started = time.monotonic()
        row = {"path": name, "expectedBytes": len(expected), "expectedSha256": hashlib.sha256(expected).hexdigest()}
        try:
            actual = fetch(origin+"/"+name, len(expected))
            row.update(actualBytes=len(actual), actualSha256=hashlib.sha256(actual).hexdigest(),
                       match=actual == expected)
        except Exception as exc:
            row.update(match=False, error=str(exc))
        row["elapsedMs"] = round((time.monotonic()-started)*1000)
        rows.append(row)
    return {"origin": origin, "scope": "full" if full else "sample", "totalTiles": total_tiles,
            "checkedTiles": sum(bool(TILE.fullmatch(Path(r["path"]).name)) for r in rows),
            "status": "byte-match-only" if all(r["match"] for r in rows) else "failed",
            "files": rows}

class Fixture(unittest.TestCase):
    def test_audit(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            data = root/"data"
            data.mkdir()
            for name in ("index.html", "topology.js"):
                (root/name).write_text(name)
            for name in list(CORE)+[f"{n}_75.json" for n in range(10)]:
                (data/name).write_text(name)
            origin = "https://example.vercel.app"
            fetch = lambda url, size: (root/url.removeprefix(origin+"/")).read_bytes()
            result = audit(origin, root, data, fetch=fetch)
            self.assertEqual((result["status"], result["checkedTiles"]), ("byte-match-only", 6))
            self.assertEqual(audit(origin, root, data, True, fetch)["checkedTiles"], 10)
            self.assertEqual(audit(origin, root, data, fetch=lambda u,n: b"wrong")["status"], "failed")
            with self.assertRaises(ValueError):
                audit("https://evil.example", root, data, fetch=fetch)
            (data/"evil.json").write_text("{}")
            with self.assertRaises(ValueError):
                inventory(root, data)

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("origin", nargs="?")
    parser.add_argument("checkout", nargs="?")
    parser.add_argument("data", nargs="?")
    parser.add_argument("--full", action="store_true")
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args()
    if args.self_test:
        unittest.main(argv=["deployment_bytes"], exit=True)
    if not all((args.origin, args.checkout, args.data)):
        parser.error("origin, checkout, data required")
    result = audit(args.origin, args.checkout, args.data, args.full)
    print(json.dumps(result, indent=2))
    raise SystemExit(0 if result["status"] == "byte-match-only" else 1)
