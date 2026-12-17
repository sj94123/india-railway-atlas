"""Emit bounded, reconstructable JSON evidence; no publication or durable bundle."""
import hashlib
import json
import os
import pathlib
import sys

LIMIT = 128 * 1024
CHUNK = 2048
NAMES = ("evidence-index.json", "source-review.json",
         "fresh-snapshot-report.json", "fresh-browser-report.json")


def require(ok, message):
    if not ok:
        raise ValueError(message)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def prepare(root, env):
    require(env.get("STAGE_HANDOFF_MODE") == "ephemeral" and
            env.get("FREE_STORAGE_CONFIRMED") == "false" and
            env.get("EPHEMERAL_REVIEW_CONFIRMED") == "true", "wrong review mode")
    require(root.is_dir() and not root.is_symlink(), "invalid evidence directory")
    require(set(p.name for p in root.iterdir()) == set(NAMES), "unexpected evidence inventory")
    docs = {}
    for name in NAMES:
        p = root / name
        require(p.is_file() and not p.is_symlink() and 0 < p.stat().st_size <= 8*1024**2,
                "invalid evidence file: " + name)
        raw = p.read_bytes()
        obj = json.loads(raw)
        compact = json.dumps(obj, ensure_ascii=True, sort_keys=True,
                             separators=(",", ":"), allow_nan=False).encode("ascii")
        require(len(compact) <= LIMIT, "compact log evidence exceeds cap: " + name)
        docs[name] = (raw, obj, compact)
    index = docs[NAMES[0]][1]
    require(index["candidateCommit"] == env["GITHUB_SHA"] and
            index["runId"] == int(env["GITHUB_RUN_ID"]) and
            index["runAttempt"] == int(env["GITHUB_RUN_ATTEMPT"]) == 1,
            "wrong evidence run/revision")
    require(set(index["files"]) == set(NAMES[1:]), "wrong indexed inventory")
    for name in NAMES[1:]:
        raw, obj, _ = docs[name]
        require(index["files"][name] == {"bytes": len(raw), "sha256": sha(raw)},
                "indexed report hash mismatch")
        require(obj["candidateCommit"] == index["candidateCommit"] and
                obj["bindingSha256"] == index["bindingSha256"], "report identity mismatch")
    return docs


def emit(root, env, output=print):
    docs = prepare(root, env)
    output("EPHEMERAL_REVIEW_ONLY no retained bundle; not production acceptance")
    for name, (raw, _, compact) in docs.items():
        output(f"EVIDENCE {name} raw_sha256={sha(raw)} compact_sha256={sha(compact)} "
               f"compact_bytes={len(compact)}")
        # Rejoin numbered ASCII chunks without separators to verify compact SHA.
        for pos in range(0, len(compact), CHUNK):
            output(f"EVIDENCE_CHUNK {name} {pos//CHUNK:04d} " +
                   compact[pos:pos+CHUNK].decode("ascii"))


if __name__ == "__main__":
    emit(pathlib.Path(sys.argv[1]), os.environ)
