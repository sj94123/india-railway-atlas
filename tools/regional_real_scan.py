"""Real pinned regional scan stage, not a downloader or authorization gate.

The outer reviewed launcher must supply independently enforced containment,
absolute job deadlines, verified metadata and an exclusive scratch mount.
This stage verifies local bytes again and runs the actual v3 filter and scanner.
No raw objects, route qualification or durable outputs are published.
"""
import argparse
from collections import Counter
import hashlib
import datetime
import importlib.metadata
import json
import math
from pathlib import Path
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from filter_railway import filter_candidate
from regional_real_gate_draft import Pin, verify_local
from regional_scanner_91 import CASES, osmium_reader, report, seed

PIN = Pin("central-zone-261215.osm.pbf", 353445727, "fead1bd735e7b6826b737fb5bd102fe4")
URL = "https://download.geofabrik.de/asia/india/central-zone/" + PIN.name
POLICY = "6060da77688a756c8d5a318418f64bd8c530fe4ffb44df76f5220c357abf16a7"
# Frozen a23c1ba2 data/stations.json; lon, lat. These are reference locations,
# not official station positions or fresh polygon proof.
REFS = {
    "INDB": (560706957, 75.868472, 22.717006),
    "DWX": (664210317, 76.051964, 22.978023),
    "KMJ": (784366653, 79.328428, 27.539930),
    "MRDD": (1596324999, 76.449598, 21.742631),
    "GPC": (2053311072, 79.266249, 22.951991),
}
CAP = 16 * 1024

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

class Passes:
    def __init__(self, deadline):
        self.deadline = deadline
        self.started, self.completed = Counter(), Counter()

    def check(self):
        if time.monotonic() >= self.deadline:
            raise TimeoutError("scan_deadline")

    def observe(self, name, event):
        self.check()
        if event == "started":
            self.started[name] += 1
        elif event == "completed" and self.completed[name] < self.started[name]:
            self.completed[name] += 1
        else:
            raise ValueError("pass_order")

    def wrap(self, label, reader, locations):
        def read(mode, wanted):
            name = label + ":scanner:" + mode
            self.observe(name, "started")
            for row in reader(mode, wanted):
                self.check()
                if mode == "inventory":
                    for code in CASES:
                        if row["key"] == seed(code):
                            locations[label][code] = row.get("location")
                yield row
            self.observe(name, "completed")
        return read

    def evidence(self):
        return {"started": dict(self.started), "completed": dict(self.completed),
                "allStartedCompleted": self.started == self.completed,
                "unit": "logical completed iterations or named CLI command, not physical reads"}

def geometry(locations):
    if {c: row[0] for c, row in REFS.items()} != CASES:
        raise ValueError("seed_reference_binding")
    result = {}
    for code, (nid, lon, lat) in REFS.items():
        loc = locations["raw"].get(code)
        item = {"seed": "n" + str(nid), "retainedLonLat": [lon, lat],
                "rawLonLat": None, "filteredLonLat": None, "distanceM": None,
                "rawFilteredMatch": None,
                "datedPolygonVerified": False}
        if loc is not None:
            if (len(loc) != 2 or not all(math.isfinite(v) for v in loc)
                    or not -180 <= loc[0] <= 180 or not -90 <= loc[1] <= 90):
                raise ValueError("invalid_seed_location")
            item["rawLonLat"] = loc
            a = math.sin(math.radians(loc[1] - lat) / 2) ** 2
            a += (math.cos(math.radians(lat)) * math.cos(math.radians(loc[1]))
                  * math.sin(math.radians(loc[0] - lon) / 2) ** 2)
            item["distanceM"] = round(12742000 * math.asin(math.sqrt(min(1, a))), 2)
        other = locations["filtered"].get(code)
        if other is not None:
            if (len(other) != 2 or not all(math.isfinite(v) for v in other)
                    or not -180 <= other[0] <= 180 or not -90 <= other[1] <= 90):
                raise ValueError("invalid_filtered_seed_location")
            item["filteredLonLat"] = other
        if loc is not None and other is not None:
            item["rawFilteredMatch"] = loc == other
            if loc != other:
                raise ValueError("filtered_seed_location_changed")
        result[code] = item
    return result

def audit_summary(v3, passes):
    inventory = v3["stopAreaInventory"]
    requested = {m["type"] for rel in inventory["relations"] for m in rel["members"]}
    if not requested <= {"n", "w", "r"}:
        raise ValueError("unexpected_member_type")
    expected = {"filter:tags-filter-command", "raw:stop_areas", "filtered:stop_areas"}
    expected |= {label + ":members:" + kind for label in ("raw", "filtered") for kind in requested}
    observed = {name for name in passes.started if ":scanner:" not in name}
    if observed != expected or any(passes.completed[name] != 1 for name in expected):
        raise ValueError("filter_pass_inventory")
    for label in ("raw", "filtered"):
        for mode in ("inventory", "ways"):
            if passes.completed[label + ":scanner:" + mode] != 1:
                raise ValueError("scanner_pass_inventory")
    keys = ("rawRelationCount", "filteredRelationCount", "rawTypedMemberCount",
            "filteredTypedMemberCount", "coverageCategories", "invalidRelationTypeCount",
            "relationsWithMissingSourceMembers")
    return {**{key: inventory[key] for key in keys},
            "missingSourceMemberOccurrences": sum(len(row["missingFromSource"])
                                                   for row in inventory["relationSummaries"]),
            "expectedFilterPasses": sorted(expected),
            "scope": inventory["scope"]}


def run(source, deadline, passes):
    source = source.resolve(strict=True)
    if source.name != PIN.name or not source.is_file():
        raise ValueError("source_path")
    if source.stat().st_size != PIN.length:
        raise ValueError("source_size")
    filtered = source.parent / "regional-filtered.osm.pbf"
    detail = source.parent / "regional-v3-detail.json"
    if filtered.exists() or detail.exists() or filtered.is_symlink() or detail.is_symlink():
        raise ValueError("scratch_outputs_exist")
    if importlib.metadata.version("osmium") != "4.4.0":
        raise ValueError("pyosmium_version")
    cli_package = subprocess.check_output(
        ["dpkg-query", "-W", "-f=${Version}", "osmium-tool"], text=True)
    if cli_package.strip() != "1.16.0-1build1":
        raise ValueError("osmium_package")
    with source.open("rb") as stream:
        identity = verify_local(stream, PIN, passes.check)
    v3 = filter_candidate(source, filtered, detail, identity["sha256"],
                          source_url=URL, observe=passes.observe)
    if v3["policySha256"] != POLICY or v3["fixture"]:
        raise ValueError("filter_policy")
    locations = {"raw": {}, "filtered": {}}
    findings = report(passes.wrap("raw", osmium_reader(source), locations),
                      passes.wrap("filtered", osmium_reader(filtered), locations), deadline)
    if not passes.evidence()["allStartedCompleted"]:
        raise ValueError("incomplete_passes")
    audit = audit_summary(v3, passes)
    timestamp = datetime.datetime.fromisoformat(v3["upstream"]["replicationTimestamp"].replace("Z", "+00:00"))
    # Dated Geofabrik extract should have replication date on or just before
    # its file date. This is a sanity check, not independently verified polygon.
    if timestamp.tzinfo is None or not (
            datetime.datetime(2026, 12, 14, tzinfo=datetime.timezone.utc)
            <= timestamp <= datetime.datetime(2026, 12, 16, tzinfo=datetime.timezone.utc)):
        raise ValueError("replication_date_outside_expected_window")
    # Retain summary evidence only; no bulk relation/member lists.
    cases = {}
    for code, row in findings["cases"].items():
        cases[code] = {k: v for k, v in row.items() if k not in (
            "rawExactCodeObjects", "filteredExactCodeObjects", "rawParentAreas",
            "filteredParentAreas")}
        cases[code].update({k + "Count": len(row[k]) for k in (
            "rawExactCodeObjects", "filteredExactCodeObjects", "rawParentAreas",
            "filteredParentAreas")})
    result = {
        "schema": "regional-real-scan-v1", "status": "complete-scan-stage-only",
        "source": {**identity, "url": URL, "timestamp": v3["upstream"]["replicationTimestamp"]},
        "filtered": v3["filtered"], "policySha256": POLICY,
        "v3Audit": audit, "datedPolygonVerified": False,
        "geographyStatus": "unverified-polygon",
        "fileSha256": {str(p.relative_to(ROOT)): sha(p) for p in (
            ROOT / "scripts/filter_railway.py", ROOT / "tools/regional_scanner_91.py",
            Path(__file__).resolve())},
        "versions": {"pyosmium": "4.4.0", "osmiumToolPackage": cli_package.strip()},
        "metadataRun": 50251253857, "fixtureRun": 50251150108,
        "seedGeometry": geometry(locations), "cases": cases,
        "outsideNotTested": findings["outsideNotTested"],
        "rawWaysScanned": findings["rawWaysScanned"],
        "filteredWaysScanned": findings["filteredWaysScanned"],
        "passes": passes.evidence(),
        "qualifiedCases": 0, "automaticRoutingCredit": 0, "officialVerification": False,
        "requiresOuterCleanupEvidence": True,
    }
    passes.check()
    return result

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("--work-deadline", type=float, required=True,
                        help="Absolute host monotonic deadline, no reset after setup")
    args = parser.parse_args()
    deadline = args.work_deadline
    if not math.isfinite(deadline) or not 0 < deadline - time.monotonic() <= 960:
        parser.error("absolute work deadline must be within 960 seconds")
    passes = Passes(deadline)
    try:
        value = run(args.source, deadline, passes)
        payload = json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)
        if len(payload.encode("ascii")) > CAP:
            raise ValueError("report_cap")
        print(payload, flush=True)
        return 0
    except Exception as exc:
        # Sanitized type only. The launcher owns cleanup, including interrupted
        # children; no status from this stage alone can authorize publication.
        print(json.dumps({"schema": "regional-real-scan-v1", "status": "incomplete",
                          "failureType": type(exc).__name__, "passes": passes.evidence(),
                          "qualifiedCases": 0, "automaticRoutingCredit": 0,
                          "requiresOuterCleanupEvidence": True}, sort_keys=True), flush=True)
        return 2

if __name__ == "__main__":
    raise SystemExit(main())
