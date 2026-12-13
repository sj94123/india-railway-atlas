"""Candidate-only OSM filter policy and byte-level provenance; never publishes data."""
import argparse
import datetime
import hashlib
import json
import pathlib
import subprocess

# Acquisition intentionally retains lifecycle candidates including nonrail/ambiguous
# values, so the independent output verifier can account for their exclusions.
# This is not the rail geometry eligibility predicate.
POLICY_VERSION = 2
EXPRESSIONS = (
    "w/railway=rail,narrow_gauge,construction,proposed,disused,abandoned",
    "w/construction:railway",
    "w/proposed:railway",
    "w/disused:railway",
    "w/abandoned:railway",
    "nwr/railway=station,halt",
)


def sha256(path):
    digest = hashlib.sha256()
    with pathlib.Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def command_text(*args):
    return subprocess.check_output(args, text=True).strip()


def filter_candidate(source, output, evidence, expected_sha256, source_url=None, fixture=False):
    source, output, evidence = map(lambda p: pathlib.Path(p).resolve(), (source, output, evidence))
    if len({source, output, evidence}) != 3 or output.exists() or evidence.exists():
        raise ValueError("Candidate paths must be distinct and outputs must not exist")
    if not fixture and (not source_url or not source_url.startswith("https://")):
        raise ValueError("Record the actual upstream HTTPS download URL")
    if fixture and source_url:
        raise ValueError("Synthetic fixture cannot claim an upstream URL")
    digest = sha256(source)
    if digest != expected_sha256:
        raise ValueError("Upstream SHA-256 does not match pinned input")
    timestamp = command_text("osmium", "fileinfo", "-g",
                             "header.option.osmosis_replication_timestamp", str(source))
    # Require an explicit PBF replication timestamp, not the local download time.
    if not timestamp or datetime.datetime.fromisoformat(timestamp.replace("Z", "+00:00")).tzinfo is None:
        raise ValueError("Upstream PBF lacks a timezone-aware replication timestamp")
    version = command_text("osmium", "--version")
    command = ["osmium", "tags-filter", str(source), *EXPRESSIONS, "-o", str(output)]
    subprocess.run(command, check=True)
    if sha256(source) != digest:
        raise ValueError("Upstream input changed while filtering")
    policy = {"version": POLICY_VERSION, "expressions": list(EXPRESSIONS),
              "includeReferencedObjects": True, "role": "broad-acquisition",
              "eligibleOutputPolicyVersion": 2}
    report = {
        "schemaVersion": 1, "fixture": fixture, "policy": policy,
        "policySha256": hashlib.sha256(json.dumps(policy, sort_keys=True, separators=(",", ":")).encode()).hexdigest(),
        "upstream": {"url": source_url, "sha256": digest, "bytes": source.stat().st_size,
                     "replicationTimestamp": timestamp},
        "filter": {"command": command, "osmiumVersion": version},
        "filtered": {"sha256": sha256(output), "bytes": output.stat().st_size},
    }
    # Evidence is written only after a successful filter and immutable-input check.
    with evidence.open("x", encoding="utf-8") as stream:
        json.dump(report, stream, indent=2, sort_keys=True)
        stream.write("\n")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=pathlib.Path)
    parser.add_argument("output", type=pathlib.Path)
    parser.add_argument("evidence", type=pathlib.Path)
    parser.add_argument("--expected-sha256", required=True)
    parser.add_argument("--source-url")
    parser.add_argument("--fixture", action="store_true")
    args = parser.parse_args()
    filter_candidate(args.source, args.output, args.evidence, args.expected_sha256,
                     source_url=args.source_url, fixture=args.fixture)
