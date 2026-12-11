"""Read-only byte-level comparison of a checked-out static snapshot and production."""
import concurrent.futures
import hashlib
import json
import pathlib
import re
import time
import urllib.request

ROOT = pathlib.Path("data")
BASE = "https://india-railway-atlas-strata-7e6b.vercel.app/data/"
manifest = json.loads((ROOT / "manifest.json").read_bytes())
cells = manifest["cells"]
assert len(cells) == len(set(cells))
assert all(re.fullmatch(r"[0-9]+_[0-9]+", c) for c in cells)
assert {p.stem for p in ROOT.glob("*.json") if re.fullmatch(r"[0-9]+_[0-9]+", p.stem)} == set(cells)
names = ["manifest.json", "stations.json", "station-audit.json", "overview.json"] + [c + ".json" for c in sorted(cells)]
stamp = hashlib.sha256((ROOT / "manifest.json").read_bytes()).hexdigest()

def fetch(name):
    url = BASE + name + "?snapshot_check=" + stamp
    for attempt in range(3):
        try:
            with urllib.request.urlopen(url, timeout=20) as response:
                return response.read()
        except (OSError, TimeoutError):
            if attempt == 2:
                raise
            time.sleep(2 ** attempt)

def check(name):
    expected = hashlib.sha256((ROOT / name).read_bytes()).hexdigest()
    actual = hashlib.sha256(fetch(name)).hexdigest()
    if actual != expected:
        raise AssertionError(f"{name}: local {expected}, deployed {actual}")
    return name, actual

# If deployment is still changing, wait briefly for the exact committed manifest.
for attempt in range(12):
    try:
        check("manifest.json")
        break
    except (AssertionError, OSError, TimeoutError) as exc:
        if attempt == 11:
            raise
        print("Waiting for exact deployed manifest:", exc, flush=True)
        time.sleep(5)
with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
    hashes = dict(pool.map(check, names))
check("manifest.json")
print("PASS deployed SHA256 equality:", len(cells), "tiles and", len(names)-len(cells), "summary files")
print("Manifest SHA256:", stamp)
print("All file digests:", json.dumps(hashes, sort_keys=True))
