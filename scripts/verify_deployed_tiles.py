"""Read-only byte comparison against an exact checked-out release; no deployment credentials."""
import argparse
import concurrent.futures
import hashlib
from html.parser import HTMLParser
from urllib.parse import urlsplit, unquote
import json
import pathlib
import re
import subprocess
import time
import urllib.request

BASE = "https://india-railway-atlas-strata-7e6b.vercel.app/"
APP_PREFIX = "@app/"

def digest(data):
    return hashlib.sha256(data).hexdigest()

def expected_files(root):
    manifest = json.loads((root / "manifest.json").read_bytes())
    cells = manifest["cells"]
    assert len(cells) == len(set(cells))
    assert all(re.fullmatch(r"[0-9]+_[0-9]+", c) for c in cells)
    assert {p.stem for p in root.glob("*.json") if re.fullmatch(r"[0-9]+_[0-9]+", p.stem)} == set(cells)
    names = ["manifest.json", "stations.json", "station-audit.json", "overview.json"] + [c + ".json" for c in sorted(cells)]
    return {name: digest((root / name).read_bytes()) for name in names}

class LocalAssets(HTMLParser):
    """Collect local script and stylesheet entry points in static HTML."""
    def __init__(self):
        super().__init__()
        self.paths = set()

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        value = (attrs.get("src") if tag == "script" else
                 attrs.get("href") if tag == "link" and
                 set((attrs.get("rel") or "").lower().split()) &
                 {"stylesheet", "modulepreload"} else None)
        if not value:
            return
        url = urlsplit(value)
        if url.scheme or url.netloc:
            return
        path = unquote(url.path).lstrip("/")
        if not path or any(p in {".", "..", ""} for p in path.split("/")):
            raise ValueError(f"Unsupported local asset path: {value}")
        if not re.fullmatch(r"[A-Za-z0-9_./-]+", path):
            raise ValueError(f"Unsupported local asset path: {value}")
        self.paths.add(path)

def expected_app(root):
    html = (root / "index.html").read_bytes()
    parser = LocalAssets()
    parser.feed(html.decode("utf-8"))
    tracked = subprocess.check_output(
        ["git", "ls-files", "-z"], cwd=root).decode().split(chr(0))
    paths = parser.paths | {
        p for p in tracked if p.endswith((".js", ".mjs", ".css"))
        and p.split("/")[0] not in {"tests", "scripts", ".github"}
    }
    return {APP_PREFIX + path: digest((root / path).read_bytes())
            for path in sorted({"index.html"} | paths)}

def fetch(name):
    if name.startswith(APP_PREFIX):
        path = name[len(APP_PREFIX):]
        path = "" if path == "index.html" else path
    else:
        path = "data/" + name
    url = BASE + path + "?snapshot_check=" + str(time.time_ns())
    for attempt in range(3):
        try:
            req = urllib.request.Request(url, headers={"Cache-Control": "no-cache"})
            with urllib.request.urlopen(req, timeout=15) as response:
                return response.read()
        except (OSError, TimeoutError):
            if attempt == 2:
                raise
            time.sleep(2 ** attempt)

def verify(expected, fetch_bytes, wait_seconds, clock=time.monotonic, sleep=time.sleep):
    def check(name):
        actual = digest(fetch_bytes(name))
        if actual != expected[name]:
            raise AssertionError(f"{name}: expected {expected[name]}, deployed {actual}")
        return name, actual

    gates = ["manifest.json"] + sorted(n for n in expected if n.startswith(APP_PREFIX))

    def check_gates():
        for name in gates:
            check(name)

    deadline = clock() + wait_seconds
    while True:
        try:
            check_gates()
            break
        except (AssertionError, OSError, TimeoutError) as exc:
            if clock() >= deadline:
                raise RuntimeError("Expected release manifest or app not ready on production; tile integrity not assessed") from exc
            print("Awaiting exact release manifest and app:", exc, flush=True)
            sleep(min(10, max(0, deadline - clock())))
    # Once manifest matches, never retry away a mismatching tile. Recheck the
    # manifest even after failure to distinguish a moving deployment.
    try:
        with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
            hashes = dict(pool.map(check, expected))
    except (AssertionError, OSError, TimeoutError) as exc:
        try:
            check_gates()
        except (AssertionError, OSError, TimeoutError) as changed:
            raise RuntimeError("Production manifest changed or app changed, or either became unavailable during verification; no integrity verdict") from changed
        raise RuntimeError("Expected manifest and app are live but a release file failed integrity/download verification") from exc
    try:
        check_gates()
    except (AssertionError, OSError, TimeoutError) as changed:
        raise RuntimeError("Production manifest changed or app changed, or either became unavailable during verification; no integrity verdict") from changed
    return hashes

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--revision", required=True, help="Exact expected checked-out Git commit")
    parser.add_argument("--wait-seconds", type=int, default=600)
    parser.add_argument("--gate-only", action="store_true", help="Recheck app and manifest after browser tests")
    args = parser.parse_args()
    actual = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
    if actual != args.revision:
        raise SystemExit(f"Wrong checkout: expected {args.revision}, got {actual}")
    if subprocess.check_output(["git", "status", "--porcelain", "--untracked-files=no"], text=True).strip():
        raise SystemExit("Refusing to verify dirty tracked files against a committed revision")
    expected = expected_files(pathlib.Path("data"))
    app = expected_app(pathlib.Path("."))
    expected.update(app)
    if args.gate_only:
        expected = {"manifest.json": expected["manifest.json"], **app}
    print("Checking expected release revision:", actual, flush=True)
    hashes = verify(expected, fetch, args.wait_seconds)
    if args.gate_only:
        print("PASS post-browser app and manifest SHA256 equality")
    else:
        print("PASS deployed SHA256 equality:", len(hashes)-len(app)-4, "tiles and 4 summary files;", len(app), "app files")
    print("Manifest SHA256:", hashes["manifest.json"])
    print("All file digests:", json.dumps(hashes, sort_keys=True))

if __name__ == "__main__":
    main()
