"""Bounded log evidence; full local validation stays intact, no retained bundle."""
import argparse
import collections
import hashlib
import json
import os
import pathlib
import re

LIMIT = 128 * 1024
CHUNK = 2048
NAMES = ("evidence-index.json", "source-review.json",
         "fresh-snapshot-report.json", "fresh-browser-report.json")
SUMMARY = "source-review-summary-v1"
HEX = r"[0-9a-f]{64}"


def require(ok, message):
    if not ok:
        raise ValueError(message)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def canonical(obj):
    return json.dumps(obj, ensure_ascii=True, sort_keys=True,
                      separators=(",", ":"), allow_nan=False).encode("ascii")


def source_summary(obj):
    # Only the two known unbounded inventories are summarized. Every other
    # field (including category counts and provenance) remains unchanged.
    metrics = obj["metrics"]
    ways = metrics["externalSourceWays"]
    excluded = ways["excludedWayIds"]
    areas = metrics["unresolvedStationAreas"]
    require(isinstance(excluded, dict) and isinstance(areas, list),
            "unexpected source inventory shape")
    require(dict(collections.Counter(excluded.values())) == ways["excludedCategories"],
            "source exclusion categories mismatch")
    sample_keys = sorted(excluded)[:8]
    def descriptor(value, sample):
        return {"representation": "count-digest-labeled-sample",
                "count": len(value), "canonicalSha256": sha(canonical(value)),
                "sample": sample, "sampleCount": len(sample),
                "omittedCount": len(value)-len(sample)}
    return {**obj, "logRepresentation": SUMMARY,
            "metrics": {**metrics,
                        "externalSourceWays": {**ways, "excludedWayIds":
                            descriptor(excluded, {k: excluded[k] for k in sample_keys})},
                        "unresolvedStationAreas": descriptor(areas, areas[:8])}}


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
        compact = canonical(obj)
        require("logRepresentation" not in obj, "reserved log representation")
        if name == NAMES[1] and len(compact) > LIMIT:
            compact = canonical(source_summary(obj))
        require(len(compact) <= LIMIT,
                f"compact log evidence exceeds cap: {name} bytes={len(compact)} raw_sha256={sha(raw)}")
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
    require(docs[NAMES[3]][1]["machineReportSha256"] == sha(docs[NAMES[2]][0]),
            "browser route report digest mismatch")
    return docs


def reconstruct(lines, candidate, run_id, attempt):
    """Verify complete numbered chunks from plain or timestamp-prefixed job logs.

    Original raw report digests are runner attestations, not reconstructed raw
    bytes. Canonical emitted payload digests are independently reproducible.
    """
    require(re.fullmatch(r"[0-9a-f]{40}", candidate) and type(run_id) is int
            and run_id > 0 and attempt == 1, "invalid expected run identity")
    heads, chunks = {}, {}
    for line in lines:
        line = re.sub(r"^\d{4}-\d{2}-\d{2}T\S+ ", "", line.rstrip("\r\n"))
        if line.startswith("EVIDENCE "):
            m = re.fullmatch(r"EVIDENCE (\S+) raw_sha256=(" + HEX +
                             r") raw_bytes=(\d+) compact_sha256=(" + HEX +
                             r") compact_bytes=(\d+)", line)
            require(m is not None, "invalid evidence header")
            name, raw_sha, raw_len, compact_sha, length = m.groups()
            require(name in NAMES and name not in heads, "duplicate or unknown evidence header")
            require(0 < int(raw_len) <= 8*1024**2 and 0 < int(length) <= LIMIT,
                    "invalid evidence size")
            heads[name] = (raw_sha, int(raw_len), compact_sha, int(length))
            chunks[name] = []
        elif line.startswith("EVIDENCE_CHUNK "):
            m = re.fullmatch(r"EVIDENCE_CHUNK (\S+) (\d{4}) (.*)", line)
            require(m is not None, "invalid evidence chunk")
            name, pos, chunk = m.groups()
            require(name in heads and int(pos) == len(chunks[name]), "missing, duplicate or unordered chunk")
            left = heads[name][3] - int(pos)*CHUNK
            require(left > 0 and len(chunk) == min(CHUNK, left) and chunk.isascii(),
                    "wrong chunk length")
            chunks[name].append(chunk)
    require(set(heads) == set(NAMES), "incomplete evidence inventory")
    docs = {}
    for name in NAMES:
        payload = "".join(chunks[name]).encode("ascii")
        require(len(payload) == heads[name][3] and sha(payload) == heads[name][2],
                "compact payload length/digest mismatch")
        docs[name] = json.loads(payload)
        require(canonical(docs[name]) == payload, "noncanonical evidence payload")
    index = docs[NAMES[0]]
    binding = index["bindingSha256"]
    require(isinstance(binding, str) and re.fullmatch(HEX, binding), "invalid binding hash")
    require(index["candidateCommit"] == candidate and index["runId"] == run_id and
            index["runAttempt"] == attempt and index["status"] == "review-required-not-accepted",
            "wrong run/revision/status")
    require(set(index["files"]) == set(NAMES[1:]), "wrong indexed inventory")
    for name in NAMES[1:]:
        raw_sha, raw_len, _, _ = heads[name]
        require(index["files"][name] == {"bytes": raw_len, "sha256": raw_sha},
                "raw attestation differs from index")
        require(docs[name]["candidateCommit"] == candidate and
                docs[name]["bindingSha256"] == binding, "report identity mismatch")
        require("logRepresentation" not in docs[name] or
                (name == NAMES[1] and docs[name]["logRepresentation"] == SUMMARY),
                "unexpected summary representation")
    require(docs[NAMES[3]]["machineReportSha256"] == heads[NAMES[2]][0],
            "browser route report digest mismatch")
    return docs


def emit(root, env, output=print):
    docs = prepare(root, env)
    lines = []
    for name, (raw, _, compact) in docs.items():
        lines.append(f"EVIDENCE {name} raw_sha256={sha(raw)} raw_bytes={len(raw)} "
                     f"compact_sha256={sha(compact)} compact_bytes={len(compact)}")
        for pos in range(0, len(compact), CHUNK):
            lines.append(f"EVIDENCE_CHUNK {name} {pos//CHUNK:04d} " +
                         compact[pos:pos+CHUNK].decode("ascii"))
    # Exercise exactly the downstream decoder before emitting any acceptance evidence.
    reconstruct(lines, env["GITHUB_SHA"], int(env["GITHUB_RUN_ID"]), int(env["GITHUB_RUN_ATTEMPT"]))
    output("EPHEMERAL_REVIEW_ONLY no retained bundle; not production acceptance")
    for line in lines:
        output(line)


def diagnostic(root, env, output=print):
    """Failure-only bounded evidence, never accepted by reconstruct()."""
    output("EPHEMERAL_FAILURE_DIAGNOSTIC not complete review evidence")
    for name in NAMES:
        p = root / name
        if not p.is_file() or p.is_symlink():
            continue
        size = p.stat().st_size
        meta = {"file": name, "rawBytes": size, "candidateCommit": env.get("GITHUB_SHA"),
                "runId": env.get("GITHUB_RUN_ID"), "runAttempt": env.get("GITHUB_RUN_ATTEMPT")}
        if 0 < size <= 8*1024**2:
            raw = p.read_bytes()
            meta["rawSha256"] = sha(raw)
            try:
                obj = json.loads(raw)
                if name == NAMES[1]:
                    reduced = source_summary(obj)
                elif name == NAMES[2]:
                    reduced = {k:obj.get(k) for k in ("coverage","minimumThresholds",
                        "automaticDirectionalSuccesses","historicalSelectedDirectionalSuccesses")}
                    reduced["pairStatuses"] = [
                        {"a":x.get("a"),"b":x.get("b"),"status":x.get("status"),
                         "automatic":[v.get("status") for v in x.get("automatic",[])]}
                        for x in obj.get("pairs",[])]
                    # Keep reason and census counts only if bounded; never drop the base
                    # diagnostics simply because optional census metadata is too large.
                    counters = {"reasons": obj.get("reasons", {}),
                                "sourceAvailabilityCounts": obj.get("sourceAvailabilitySample", {}).get("counts", {})}
                    reduced["trackStatuses"] = [
                        {"id":x.get("id"),"tile":x.get("tile"),"status":x.get("status")}
                        for x in obj.get("trackSamples",[])]
                    if len(canonical({**reduced, **counters})) <= 16*1024:
                        reduced.update(counters)
                    else:
                        reduced["countersOmitted"] = "bounded diagnostic size exceeded"
                elif name == NAMES[3]:
                    reduced = {"cases":[{k:x.get(k) for k in ("kind","mode","status")}
                                        for x in obj.get("cases",[])]}
                else:
                    reduced = obj
                if len(canonical(reduced)) <= 16*1024:
                    meta["diagnosticOnly"] = reduced
                else:
                    meta["diagnosticOmitted"] = "bounded diagnostic size exceeded"
            except (ValueError, KeyError, TypeError, AttributeError):
                meta["diagnosticOmitted"] = "incomplete or invalid report"
        else:
            meta["diagnosticOmitted"] = "raw file outside diagnostic size limit"
        output("EVIDENCE_DIAGNOSTIC "+canonical(meta).decode("ascii"))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("path", type=pathlib.Path)
    p.add_argument("--verify-log", action="store_true")
    p.add_argument("--diagnostic", action="store_true")
    p.add_argument("--candidate")
    p.add_argument("--run-id", type=int)
    p.add_argument("--attempt", type=int)
    a = p.parse_args()
    if a.diagnostic:
        diagnostic(a.path, os.environ)
    elif a.verify_log:
        with a.path.open(encoding="utf-8") as log:
            docs = reconstruct(log, a.candidate, a.run_id, a.attempt)
        print(json.dumps(docs, indent=2, ensure_ascii=True))
    else:
        emit(a.path, os.environ)
