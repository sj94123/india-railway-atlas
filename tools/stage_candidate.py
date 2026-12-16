"""Read-only release staging; no production write or deployment capability."""
import argparse
import datetime
import hashlib
import json
import math
import pathlib
import re
import subprocess
import sys
import time
import resource

from railway_coverage import PINNED_BASELINE, git, pinned_files, verified_bytes, compare
from topology_snapshot import require, read, digest, validate
ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from filter_railway import filter_candidate, POLICY_VERSION, EXPRESSIONS, reconcile_stop_areas
from association_claims import station_claims
from raw_stop_incidence import scan_raw_ways, checked_incidence, routing_incidence
from restriction_parity import compare_source_filter, resource_binding, verify_resource_binding

PROVIDER = "https://download.geofabrik.de/asia/"
SHA = re.compile(r"[0-9a-f]{64}")
REV = re.compile(r"[0-9a-f]{40}")


def source_urls(name):
    require(re.fullmatch(r"india-[0-9]{6}\.osm\.pbf", name), "dated India extract required")
    datetime.datetime.strptime(name[6:12], "%y%m%d")
    return PROVIDER + name, PROVIDER + name + ".md5"


def source_timestamp(name, timestamp, built_at):
    """Dated provider extracts may trail UTC by a day; never substitute build time."""
    source_urls(name)
    date = datetime.datetime.strptime(name[6:12], "%y%m%d").replace(tzinfo=datetime.timezone.utc)
    header, built = (datetime.datetime.fromisoformat(x.replace("Z", "+00:00"))
                     for x in (timestamp, built_at))
    require(header.tzinfo is not None and built.tzinfo is not None, "timezone-aware source/build timestamps required")
    require(date - datetime.timedelta(days=1) <= header < date + datetime.timedelta(days=2)
            and header <= built, "implausible source timestamp for dated extract")
    return timestamp


def provider_checksum(checksum, name):
    source_urls(name)
    # GNU md5sum format, exactly one record; reject a checksum for another file.
    match = re.fullmatch(r"([0-9a-fA-F]{32}) [ *]([^\r\n]+)\r?\n?", checksum)
    require(match and match[2] == name, "provider MD5 must identify exact dated filename")
    return match[1].lower()


def md5(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "md5").hexdigest()


def write(path, obj):
    with path.open("x", encoding="utf-8") as f:
        json.dump(obj, f, sort_keys=True, separators=(",", ":"), allow_nan=False)
        f.write("\n")


def inventory(bundle):
    hashes = {}
    for p in sorted(bundle.rglob("*")):
        require(not p.is_symlink(), "symlink in bundle")
        if p.is_dir():
            continue
        require(p.is_file(), "nonregular bundle member")
        name = p.relative_to(bundle).as_posix()
        if name != "candidate-binding.json":
            hashes[name] = {"sha256": digest(p), "bytes": p.stat().st_size}
    return hashes


def baseline_hashes(repo, baseline, revision):
    entries = pinned_files(repo, revision)
    for name in ("stations.json", "station-audit.json", "overview.json"):
        entries[name] = git(repo, "rev-parse", revision + ":data/" + name).decode().strip()
    return {name: verified_bytes(baseline / name, sha) for name, sha in sorted(entries.items())}


def expected_files(manifest, *, fixture=False):
    require(manifest.get("topologySchemaVersion") == 2 and manifest.get("prototype") is True
            and manifest.get("fixture") is fixture, "fixture isolated v2 snapshot required" if fixture
            else "nonfixture isolated v2 snapshot required")
    cells = manifest["cells"]
    require(type(cells) is list and len(cells) == len(set(cells))
            and all(re.fullmatch(r"[0-9]+_[0-9]+", c) for c in cells), "invalid cells")
    return {"snapshot/" + n for n in ["manifest.json", "stations.json", "station-audit.json",
            "way-audit.json", "overview.json", *(c + ".json" for c in cells)]} | {
            "provider.md5", "filter-evidence.json", "source-validation.json", "coverage.json", "raw-stop-incidence.json"}


def canonical_json(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


def verify_acquisition(evidence):
    """Reconcile retained direct-member evidence, not independent raw PBF proof."""
    policy = {"version": POLICY_VERSION, "expressions": list(EXPRESSIONS),
              "includeReferencedObjects": True, "role": "broad-acquisition",
              "eligibleOutputPolicyVersion": 2}
    require(POLICY_VERSION == 3 and type(evidence.get("schemaVersion")) is int
            and evidence["schemaVersion"] == 1
            and canonical_json(evidence.get("policy")) == canonical_json(policy),
            "acquisition policy v3 mismatch")
    require(evidence.get("policySha256") == hashlib.sha256(
        canonical_json(policy).encode()).hexdigest(), "acquisition policy digest mismatch")

    inv = evidence.get("stopAreaInventory")
    require(type(inv) is dict and type(inv.get("relations")) is list
            and type(inv.get("memberInventory")) is dict, "missing stop-area inventory")

    def identifier(value):
        return type(value) is int and value > 0

    def member_ref(row):
        require(type(row) is dict and set(row) == {"type", "id", "role"}
                and row["type"] in ("n", "w", "r") and identifier(row["id"])
                and type(row["role"]) is str, "invalid typed stop-area member reference")
        return row["type"] + str(row["id"])

    def record(row, kind):
        geometry = {"n": "location", "w": "nodes", "r": "members"}[kind]
        require(type(row) is dict and set(row) == {"type", "id", "version", "tags", geometry}
                and row["type"] == kind and identifier(row["id"])
                and type(row["version"]) is int and row["version"] >= 0
                and type(row["tags"]) is dict
                and all(type(k) is str and type(v) is str for k, v in row["tags"].items()),
                "invalid stop-area source record")
        if kind == "r":
            require(type(row[geometry]) is list, "invalid relation member list")
            for member in row[geometry]:
                member_ref(member)
        elif kind == "w":
            require(type(row[geometry]) is list and all(identifier(n) for n in row[geometry]),
                    "invalid member way node references")
        else:
            loc = row[geometry]
            require(loc is None or (type(loc) is list and len(loc) == 2
                    and all(type(x) in (int, float) and math.isfinite(x) for x in loc)
                    and -180 <= loc[0] <= 180 and -90 <= loc[1] <= 90),
                    "invalid member node location")

    relations = {}
    requested = set()
    for row in inv["relations"]:
        record(row, "r")
        rid = row["id"]
        require(row["tags"].get("public_transport") == "stop_area"
                and rid not in relations, "duplicate or non-stop-area relation")
        relations[rid] = row
        requested.update(member_ref(member) for member in row["members"])

    members = inv["memberInventory"]
    for key, row in members.items():
        require(type(key) is str and key in requested and key[0] in "nwr",
                "unrequested typed stop-area member")
        record(row, key[0])
        require(key == row["type"] + str(row["id"]), "typed member key mismatch")
        if row["type"] == "r" and row["id"] in relations:
            require(canonical_json(row) == canonical_json(relations[row["id"]]),
                    "conflicting stop-area relation/member record")
        if row["type"] == "r" and row["tags"].get("public_transport") == "stop_area":
            require(row["id"] in relations, "member stop-area absent from relation inventory")
    # A retained relation is known to exist even if it is itself a direct member.
    require(all("r" + str(rid) not in requested or "r" + str(rid) in members
                for rid in relations), "known stop-area relation missing from member inventory")

    # Recalculate every denominator, ordered role/missing-reference summary and
    # mode signal from the retained rows. This validates internal consistency,
    # not authenticity/completeness of a coherently rewritten upstream inventory.
    expected = reconcile_stop_areas(relations, relations, members, members)
    require(canonical_json(inv) == canonical_json(expected),
            "stop-area inventory reconciliation mismatch")
    return inv


def incidence_binding(report, evidence, snapshot, manifest):
    def graph_rows():
        for cell in manifest["cells"]:
            yield from read(snapshot / (cell + ".json"))
    return {
        "sourceSha256": evidence["upstream"]["sha256"],
        "filteredInputSha256": evidence["filtered"]["sha256"],
        "report": report,
        "reconciliation": checked_incidence(report, evidence["stopAreaInventory"],
            manifest["stationAssociationClaims"], read(snapshot / "stations.json"),
            read(snapshot / "way-audit.json"), graph_rows())
    }


def verify_bundle(bundle, expected_digest, *, revision, baseline_revision, allow_fixture=False):
    """Integrity preflight, not an authorization or graph acceptance."""
    require(SHA.fullmatch(expected_digest) and REV.fullmatch(revision)
            and REV.fullmatch(baseline_revision), "exact reviewed digests required")
    binding_path = bundle / "candidate-binding.json"
    require(not binding_path.is_symlink() and digest(binding_path) == expected_digest,
            "reviewed binding digest mismatch")
    binding = read(binding_path)
    fixture = binding["status"] == "fixture-not-promotable"
    require(not fixture or allow_fixture, "fixture bundle rejected; not promotable")
    require(binding["schemaVersion"] == 1 and binding["status"] == ("fixture-not-promotable" if fixture else "staged-not-accepted")
            and binding["candidateCommit"] == revision and binding["baselineCommit"] == baseline_revision,
            "wrong staged revisions or status")
    manifest = read(bundle / "snapshot/manifest.json")
    hashes = inventory(bundle)
    require(set(hashes) == expected_files(manifest, fixture=fixture) and hashes == binding["files"],
            "bundle file set or hash mismatch")
    source = binding["source"]
    url, checksum_url = source_urls(source["filename"])
    if fixture:
        url = checksum_url = None
    require(source["url"] == url and source["checksumUrl"] == checksum_url
            and source["providerMd5"] == provider_checksum((bundle / "provider.md5").read_text(), source["filename"])
            and source["providerMd5Verified"] is (not fixture) and SHA.fullmatch(source["sha256"])
            and (not fixture or source.get("localFixtureChecksumVerified") is True),
            "provider evidence mismatch")
    f = read(bundle / "filter-evidence.json")
    require(f["fixture"] is fixture and f["upstream"]["url"] == url
            and f["upstream"]["sha256"] == source["sha256"]
            and f["upstream"]["bytes"] == source["bytes"]
            and f["filtered"]["sha256"] == manifest["inputEvidence"]["filteredInputSha256"]
            and f["filtered"]["bytes"] == manifest["inputEvidence"]["filteredInputBytes"],
            "source/filter/snapshot binding mismatch")
    verify_acquisition(f)
    require(canonical_json(manifest.get("stationAssociationClaims")) == canonical_json(station_claims(
            f, read(bundle / "snapshot/stations.json"), read(bundle / "snapshot/station-audit.json"))),
            "station association claim reconciliation mismatch")
    incidence = read(bundle / "raw-stop-incidence.json")
    require(canonical_json(manifest.get("stationRoutingIncidence")) == canonical_json(routing_incidence(
        incidence["report"], manifest["stationAssociationClaims"])), "routing incidence manifest mismatch")
    require(canonical_json(incidence) == canonical_json(incidence_binding(
        incidence["report"], f, bundle / "snapshot", manifest)),
        "raw incidence binding mismatch")
    require(f["upstream"]["replicationTimestamp"] == source["replicationTimestamp"],
            "source timestamp binding mismatch")
    source_timestamp(source["filename"], source["replicationTimestamp"], binding["builtAt"])
    base = binding["baselineSha256"]
    require(manifest["baseline"]["commit"] == baseline_revision
            and manifest["baseline"]["manifestSha256"] == base["manifest.json"]
            and manifest["baseline"]["stationsSha256"] == base["stations.json"], "baseline binding mismatch")
    coverage = read(bundle / "coverage.json")
    require(coverage["baselineCommit"] == baseline_revision
            and coverage["baselineSha256"] == {k: v for k, v in base.items()
                 if k not in {"stations.json", "station-audit.json", "overview.json"}},
            "coverage baseline mismatch")
    validation = read(bundle / "source-validation.json")
    require("externalSourceWays" in validation and validation["stations"] == manifest["stations"],
            "missing external validation evidence")
    require(type(manifest.get("restrictionEvidenceVersion")) is int and manifest["restrictionEvidenceVersion"] == 1,
            "missing restriction evidence marker")
    verify_resource_binding(bundle / "snapshot", manifest)
    parity = manifest.get("rawWayParity", {})
    require(parity.get("version") == 1 and parity.get("graphWays") == validation["externalSourceWays"]["includedWays"]
            and type(parity.get("acquiredAndGraphWays")) is int and parity["acquiredAndGraphWays"] >= parity["graphWays"]
            and SHA.fullmatch(parity.get("rawWaySetSha256", "")), "missing upstream/filter restriction parity evidence")
    return binding


def stage(source, checksum, name, output, revision, *, fixture=False):
    source, checksum, output = (p.resolve() for p in (source, checksum, output))
    require(not output.is_relative_to(ROOT) and not output.exists(), "fresh output outside checkout required")
    require(REV.fullmatch(revision) and git(ROOT, "rev-parse", "HEAD").decode().strip() == revision,
            "candidate checkout revision mismatch")
    require(not git(ROOT, "status", "--porcelain", "--untracked-files=no"), "dirty tracked checkout")
    url, checksum_url = source_urls(name)
    if fixture:
        url = checksum_url = None
    require(source.name == name, "source filename mismatch")
    checksum_text = checksum.read_text(encoding="ascii")
    expected_md5 = provider_checksum(checksum_text, name)
    require(md5(source) == expected_md5, "provider MD5 mismatch")
    source_sha = digest(source)
    base = baseline_hashes(ROOT, ROOT / "data", PINNED_BASELINE)
    output.mkdir()
    bundle = output / "bundle"
    bundle.mkdir()
    (bundle / "provider.md5").write_text(checksum_text, encoding="ascii")
    filtered = output / "rail.osm.pbf"
    evidence = filter_candidate(source, filtered, bundle / "filter-evidence.json",
                                source_sha, source_url=url, fixture=fixture)
    built_at = datetime.datetime.now(datetime.timezone.utc).isoformat()
    timestamp = source_timestamp(name, evidence["upstream"]["replicationTimestamp"], built_at)
    scan_start = time.monotonic()
    raw_incidence = scan_raw_ways(source, evidence["stopAreaInventory"])
    print("Raw incidence scan elapsed seconds:", round(time.monotonic()-scan_start, 3),
          "process peak RSS KiB:", resource.getrusage(resource.RUSAGE_SELF).ru_maxrss, flush=True)
    require(md5(source) == expected_md5 and digest(source) == source_sha, "upstream bytes changed")
    snapshot = bundle / "snapshot"
    subprocess.run([sys.executable, str(ROOT / "scripts/extract.py"), str(filtered), "--topology-v2",
                    "--output", str(snapshot), "--baseline", str(ROOT / "data"),
                    "--baseline-commit", PINNED_BASELINE, *(["--fixture"] if fixture else [])], cwd=ROOT, check=True)
    manifest_path = snapshot / "manifest.json"
    manifest = read(manifest_path)
    manifest["stationAssociationClaims"] = station_claims(evidence, read(snapshot / "stations.json"),
                                                         read(snapshot / "station-audit.json"))
    manifest["stationRoutingIncidence"] = routing_incidence(raw_incidence, manifest["stationAssociationClaims"])
    manifest_path.unlink()
    write(manifest_path, manifest)
    overview, metrics = validate(snapshot, allow_prototype=True, allow_fixture=fixture, check_overview=False,
                                 filtered_input=filtered, baseline=ROOT / "data", baseline_commit=PINNED_BASELINE)
    write(snapshot / "overview.json", overview)
    require(read(snapshot / "overview.json") == overview, "overview serialization mismatch")
    parity_start = time.monotonic()
    manifest["rawWayParity"] = compare_source_filter(source, filtered, read(snapshot / "way-audit.json").keys())
    require(manifest["rawWayParity"]["graphWays"] == metrics["externalSourceWays"]["includedWays"], "raw graph way count mismatch")
    print("Raw way parity elapsed seconds:", round(time.monotonic()-parity_start,3), "process peak RSS KiB:", resource.getrusage(resource.RUSAGE_SELF).ru_maxrss, flush=True)
    require(md5(source) == expected_md5 and digest(source) == source_sha, "upstream bytes changed during restriction parity")
    require(evidence["filtered"]["sha256"] == digest(filtered), "filtered bytes changed during restriction parity")
    manifest.update(resource_binding(snapshot, manifest))
    manifest_path.unlink()
    write(manifest_path, manifest)
    verify_resource_binding(snapshot, manifest)
    write(bundle / "source-validation.json", metrics)
    incidence_path = bundle / "raw-stop-incidence.json"
    write(incidence_path, incidence_binding(raw_incidence, evidence, snapshot, manifest))
    print("Raw incidence evidence bytes:", incidence_path.stat().st_size, flush=True)
    coverage = compare(ROOT / "data", snapshot, repo=ROOT, commit=PINNED_BASELINE)
    write(bundle / "coverage.json", coverage)
    require(baseline_hashes(ROOT, ROOT / "data", PINNED_BASELINE) == base, "baseline changed")
    require(evidence["filtered"]["sha256"] == digest(filtered), "filtered bytes changed")
    hashes = inventory(bundle)
    require(set(hashes) == expected_files(read(snapshot / "manifest.json"), fixture=fixture), "unexpected candidate files")
    binding = {"schemaVersion": 1, "status": "fixture-not-promotable" if fixture else "staged-not-accepted", "candidateCommit": revision,
               "baselineCommit": PINNED_BASELINE, "baselineSha256": base, "builtAt": built_at,
               "source": {"filename": name, "url": url, "checksumUrl": checksum_url,
                          "providerMd5": expected_md5, "providerMd5Verified": not fixture,
                          **({"localFixtureChecksumVerified": True} if fixture else {}),
                          "sha256": source_sha, "bytes": source.stat().st_size, "replicationTimestamp": timestamp},
               "files": hashes}
    write(bundle / "candidate-binding.json", binding)
    binding_sha = digest(bundle / "candidate-binding.json")
    verify_bundle(bundle, binding_sha, revision=revision, baseline_revision=PINNED_BASELINE, allow_fixture=fixture)
    print("FIXTURE; NEVER PROMOTABLE:" if fixture else "STAGED ONLY; NOT ACCEPTED:", binding_sha, flush=True)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="mode", required=True)
    s = sub.add_parser("stage")
    for key in ("source", "checksum", "output"):
        s.add_argument("--" + key, type=pathlib.Path, required=True)
    s.add_argument("--name", required=True)
    s.add_argument("--revision", required=True)
    s.add_argument("--fixture", action="store_true", help="Local synthetic input only; never promotable")
    v = sub.add_parser("verify")
    v.add_argument("--bundle", type=pathlib.Path, required=True)
    v.add_argument("--binding-sha256", required=True)
    v.add_argument("--revision", required=True)
    v.add_argument("--baseline-revision", required=True)
    v.add_argument("--allow-fixture", action="store_true", help="Inspect nonpromotable fixture only")
    a = p.parse_args()
    if a.mode == "stage":
        stage(a.source, a.checksum, a.name, a.output, a.revision, fixture=a.fixture)
    else:
        verify_bundle(a.bundle, a.binding_sha256, revision=a.revision, baseline_revision=a.baseline_revision, allow_fixture=a.allow_fixture)
        print("Integrity preflight passed; no publication authorized")


if __name__ == "__main__":
    main()
