"""Read-only byte comparison against an exact checked-out release; no deployment credentials."""
import argparse
import concurrent.futures
import hashlib
import json
import pathlib
import re
import subprocess
import time
import urllib.request

BASE = "https://india-railway-atlas-strata-7e6b.vercel.app/data/"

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

def fetch(name):
    url = BASE + name + "?snapshot_check=" + str(time.time_ns())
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

    deadline = clock() + wait_seconds
    while True:
        try:
            check("manifest.json")
            break
        except (AssertionError, OSError, TimeoutError) as exc:
            if clock() >= deadline:
                raise RuntimeError("Expected release manifest not ready on production; tile integrity not assessed") from exc
            print("Awaiting exact release manifest:", exc, flush=True)
            sleep(min(10, max(0, deadline - clock())))
    # Once manifest matches, never retry away a mismatching tile. Recheck the
    # manifest even after failure to distinguish a moving deployment.
    try:
        with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
            hashes = dict(pool.map(check, expected))
    except (AssertionError, OSError, TimeoutError) as exc:
        try:
            check("manifest.json")
        except (AssertionError, OSError, TimeoutError) as changed:
            raise RuntimeError("Production manifest changed or became unavailable during verification; no integrity verdict") from changed
        raise RuntimeError("Expected manifest is live but a release file failed integrity/download verification") from exc
    try:
        check("manifest.json")
    except (AssertionError, OSError, TimeoutError) as changed:
        raise RuntimeError("Production manifest changed or became unavailable during verification; no integrity verdict") from changed
    return hashes

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--revision", required=True, help="Exact expected checked-out Git commit")
    parser.add_argument("--wait-seconds", type=int, default=600)
    args = parser.parse_args()
    actual = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
    if actual != args.revision:
        raise SystemExit(f"Wrong checkout: expected {args.revision}, got {actual}")
    if subprocess.check_output(["git", "status", "--porcelain", "--", "data/"], text=True).strip():
        raise SystemExit("Refusing to verify dirty generated data against a committed revision")
    expected = expected_files(pathlib.Path("data"))
    print("Checking expected release revision:", actual, flush=True)
    hashes = verify(expected, fetch, args.wait_seconds)
    print("PASS deployed SHA256 equality:", len(hashes)-4, "tiles and 4 summary files")
    print("Manifest SHA256:", hashes["manifest.json"])
    print("All file digests:", json.dumps(hashes, sort_keys=True))

if __name__ == "__main__":
    main()
