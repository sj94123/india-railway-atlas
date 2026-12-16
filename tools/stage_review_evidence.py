"""Compact same-run evidence; never authorizes publication."""
import argparse
import json
import os
from pathlib import Path
from stage_candidate import PINNED_BASELINE, ROOT, digest, read, require, verify_bundle, write
from topology_snapshot import validate
from restriction_parity import scan, reconcile, verify_resource_binding
from stage_resources import BUNDLE_CAP, bundle_bytes, confirmed

def source_review(bundle, filtered, out, revision, *, fixture=False):
    binding_sha = digest(bundle / "candidate-binding.json")
    binding = verify_bundle(bundle, binding_sha, revision=revision,
                            baseline_revision=PINNED_BASELINE, allow_fixture=fixture)
    manifest = read(bundle / "snapshot/manifest.json")
    expected = manifest["inputEvidence"]["filteredInputSha256"]
    require(digest(filtered) == expected, "wrong filtered source")
    _, metrics = validate(bundle / "snapshot", allow_prototype=True,
                          allow_fixture=fixture, filtered_input=filtered,
                          baseline=ROOT / "data", baseline_commit=PINNED_BASELINE)
    require(metrics == read(bundle / "source-validation.json"),
            "independent full validation metrics differ")
    # Review has the retained filtered file, not the upstream file. Recompute its
    # complete acquired/graph-way inventory and compare to the stage-bound raw
    # source/filter parity result without claiming a second upstream scan.
    required = set(read(bundle / "snapshot/way-audit.json"))
    retained = scan(filtered, required)
    require(reconcile(retained, retained, required) == manifest["rawWayParity"],
            "retained filtered raw-way parity differs")
    verify_resource_binding(bundle / "snapshot", manifest)
    require(digest(filtered) == expected, "filtered source changed")
    require(digest(bundle / "candidate-binding.json") == binding_sha, "binding changed")
    write(out, {"schemaVersion": 1, "status": "source-validated-not-accepted",
                "candidateCommit": revision, "baselineCommit": PINNED_BASELINE,
                "bindingSha256": binding_sha, "sourceSha256": binding["source"]["sha256"],
                "filteredInputSha256": expected,
                "sourceValidationSha256": digest(bundle / "source-validation.json"),
                "validatorSha256": digest(ROOT / "tools/topology_snapshot.py"),
                "overviewSha256": digest(bundle / "snapshot/overview.json"),
                "metrics": metrics, "fixture": fixture})

def finalize(bundle, evidence):
    confirmed(os.environ.get("FREE_STORAGE_CONFIRMED"))
    names = {"source-review.json", "fresh-snapshot-report.json", "fresh-browser-report.json"}
    require(set(p.name for p in evidence.iterdir()) == names, "unexpected evidence files")
    files = {}
    for name in sorted(names):
        p = evidence / name
        require(p.is_file() and not p.is_symlink() and 0 < p.stat().st_size <= 8*1024**2,
                "invalid compact evidence file")
        files[name] = {"bytes": p.stat().st_size, "sha256": digest(p)}
    binding_sha = digest(bundle / "candidate-binding.json")
    binding = read(bundle / "candidate-binding.json")
    for name in names:
        report = read(evidence / name)
        require(report["bindingSha256"] == binding_sha and
                report["candidateCommit"] == binding["candidateCommit"], "evidence identity mismatch")
    require(binding["candidateCommit"] == os.environ["GITHUB_SHA"], "runner revision mismatch")
    index = {"schemaVersion": 1, "status": "review-required-not-accepted",
             "candidateCommit": binding["candidateCommit"], "bindingSha256": binding_sha,
             "runId": int(os.environ["GITHUB_RUN_ID"]), "runAttempt": int(os.environ["GITHUB_RUN_ATTEMPT"]),
             "files": files}
    write(evidence / "evidence-index.json", index)
    size = sum(v["bytes"] for v in files.values()) + (evidence / "evidence-index.json").stat().st_size
    bundle_bytes(bundle, cap=BUNDLE_CAP-size)
    print("Combined bundle/evidence cap checked; evidence index SHA256:", digest(evidence / "evidence-index.json"))

if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="mode", required=True)
    s = sub.add_parser("source"); s.add_argument("bundle", type=Path)
    s.add_argument("filtered", type=Path); s.add_argument("out", type=Path); s.add_argument("revision")
    f = sub.add_parser("finalize"); f.add_argument("bundle", type=Path); f.add_argument("evidence", type=Path)
    a = p.parse_args()
    if a.mode == "source":
        source_review(a.bundle, a.filtered, a.out, a.revision)
    else:
        finalize(a.bundle, a.evidence)
