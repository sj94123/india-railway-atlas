"""Read-only promotion planning for a reviewed, still-prototype v2 bundle."""
import argparse
from contextlib import redirect_stdout
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys

REV = re.compile(r"[0-9a-f]{40}")
CELL = re.compile(r"[0-9]+_[0-9]+")
CORE = {"manifest.json", "stations.json", "station-audit.json", "overview.json"}
PREFLIGHT = {"tools/promotion_preflight.py", "tests/test_promotion_preflight.py",
             "docs/promotion-preflight.md"}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def git(repo, *args):
    return subprocess.check_output(["git", "-C", str(repo), *args])


def changed(repo, base, head):
    return {p.decode() for p in git(repo, "diff", "--no-renames", "--name-only", "-z", base, head).split(b"\0") if p}


def ancestor(repo, base, head):
    require(subprocess.run(["git", "-C", str(repo), "merge-base", "--is-ancestor", base, head],
                           check=False).returncode == 0, "reviewed ancestry mismatch")


def revisions(repo, reviewed, candidate, latest):
    require(all(REV.fullmatch(x) for x in (reviewed, candidate, latest)), "exact commit SHAs required")
    head = git(repo, "rev-parse", "HEAD").decode().strip()
    require(git(repo, "rev-parse", "refs/remotes/origin/main").decode().strip() == latest,
            "latest-main tracking ref mismatch; fetch and review")
    require(git(repo, "rev-parse", "refs/remotes/origin/dev-raw-stop-incidence").decode().strip() == candidate,
            "frozen candidate tracking ref mismatch")
    ancestor(repo, reviewed, candidate)
    ancestor(repo, reviewed, latest)
    ancestor(repo, candidate, head)
    require(not git(repo, "status", "--porcelain", "--untracked-files=no"), "dirty tracked checkout")
    require(changed(repo, candidate, head) <= PREFLIGHT, "preflight checkout changed candidate code")
    drift = changed(repo, reviewed, latest)
    # Permit only clearly unrelated documentation drift; everything else requires review.
    require(all(p == "README.md" or re.fullmatch(r"docs/[A-Za-z0-9_.-]+\.md", p) for p in drift),
            "protected or unclassified latest-main changes; stop and reconcile")
    require(not any(p.startswith("data/") for p in changed(repo, latest, candidate)),
            "candidate and latest main data differ")
    return head, sorted(drift)


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def names(manifest, v2):
    cells = manifest["cells"]
    require(type(cells) is list and bool(cells) and all(type(c) is str and CELL.fullmatch(c) for c in cells)
            and len(set(cells)) == len(cells), "invalid cell list")
    if v2:
        require(manifest.get("topologySchemaVersion") == 2 and manifest.get("prototype") is True
                and manifest.get("fixture") is False, "nonfixture isolated v2 required")
    else:
        require(manifest.get("topologySchemaVersion") in (None, 1) and not manifest.get("prototype")
                and not manifest.get("fixture"), "legacy main snapshot required")
    return CORE | ({"way-audit.json"} if v2 else set()) | {c + ".json" for c in cells}


def flat_files(root, expected):
    require(root.is_dir() and not root.is_symlink(), "invalid snapshot directory")
    entries = list(root.iterdir())
    require(all(p.is_file() and not p.is_symlink() for p in entries), "nonregular snapshot member")
    require({p.name for p in entries} == expected, "unexpected or missing snapshot member")


def old_blobs(repo, revision, expected):
    rows = git(repo, "ls-tree", "-r", "-z", revision, "--", "data/").split(b"\0")
    result = {}
    for row in filter(None, rows):
        meta, path = row.decode().split("\t", 1)
        mode, kind, sha = meta.split()
        require(mode == "100644" and kind == "blob" and REV.fullmatch(sha), "nonregular main data blob")
        require(path.startswith("data/"), "unexpected data tree path")
        result[path[5:]] = sha
    require(set(result) == expected, "main data inventory mismatch")
    return result


def sha256(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def plan(repo, latest, snapshot):
    legacy = repo / "data"
    old = names(load(legacy / "manifest.json"), False)
    new = names(load(snapshot / "manifest.json"), True)
    flat_files(legacy, old)
    flat_files(snapshot, new)
    blobs = old_blobs(repo, latest, old)
    for name, sha in blobs.items():
        require(git(repo, "hash-object", "--no-filters", str(legacy / name)).decode().strip() == sha,
                "legacy checkout bytes differ from latest main")
    return [{"path": "data/" + n, "operation": "replace" if n in old and n in new else "add" if n in new else "remove",
             "oldGitBlob": blobs.get(n), "newSha256": sha256(snapshot / n) if n in new else None}
            for n in sorted(old | new)]


def check_plan_binding(operations, binding):
    planned = {r["path"][5:]: r["newSha256"] for r in operations if r["newSha256"] is not None}
    expected = {name[9:]: info["sha256"] for name, info in binding["files"].items() if name.startswith("snapshot/")}
    require(planned == expected, "planned snapshot differs from reviewed binding")


def verify_overview(snapshot, build_overview):
    manifest = load(snapshot / "manifest.json")
    records = {}
    for cell in manifest["cells"]:
        for row in load(snapshot / (cell + ".json")):
            key = (row["id"], row["run"])
            require(key not in records or records[key] == row, "conflicting tile copies")
            records[key] = row
    require(load(snapshot / "overview.json") == build_overview(records), "overview differs from tile geometry")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", required=True, type=Path)
    parser.add_argument("--binding-sha256", required=True)
    parser.add_argument("--reviewed-main", required=True)
    parser.add_argument("--candidate", required=True)
    parser.add_argument("--latest-main", required=True)
    args = parser.parse_args()
    repo = Path(__file__).resolve().parents[1]
    head, drift = revisions(repo, args.reviewed_main, args.candidate, args.latest_main)
    require(not args.bundle.is_symlink() and args.bundle.is_dir(), "invalid bundle directory")
    bundle = args.bundle.resolve()
    require(not bundle.is_relative_to(repo), "bundle must be outside checkout")
    from stage_resources import bundle_bytes
    from stage_candidate import verify_bundle, baseline_hashes, PINNED_BASELINE
    from topology_snapshot import build_overview
    with redirect_stdout(sys.stderr):
        bundle_bytes(bundle)
    binding = verify_bundle(bundle, args.binding_sha256, revision=args.candidate, baseline_revision=PINNED_BASELINE)
    require(baseline_hashes(repo, repo / "data", PINNED_BASELINE) == binding["baselineSha256"],
            "pinned baseline bytes mismatch")
    snapshot = bundle / "snapshot"
    operations = plan(repo, args.latest_main, snapshot)
    check_plan_binding(operations, binding)
    verify_overview(snapshot, build_overview)
    # Check again after reading. This is local tracking-ref validation, not a remote lease.
    require(revisions(repo, args.reviewed_main, args.candidate, args.latest_main) == (head, drift),
            "checkout changed during preflight")
    require(verify_bundle(bundle, args.binding_sha256, revision=args.candidate,
                          baseline_revision=PINNED_BASELINE) == binding, "bundle changed during preflight")
    print(json.dumps({"status": "preflight-only-not-accepted", "prototypeRetained": True,
                      "candidate": args.candidate, "preflightCommit": head, "latestMain": args.latest_main,
                      "reviewedMain": args.reviewed_main, "unrelatedMainChanges": drift,
                      "bindingSha256": args.binding_sha256, "operations": operations}, sort_keys=True))


if __name__ == "__main__":
    main()
