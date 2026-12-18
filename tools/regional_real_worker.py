"""Integrated worker stage; not a dispatchable or independently authorized gate.

Trusted host launcher must enforce dedicated cgroup, writable mounts, watchdog,
cleanup and exact reviewed revision before sending the one-time stdin release.
No fallback source, retries, publishing, credentials or persistent outputs.
"""
import argparse
import hashlib
import json
import math
from pathlib import Path
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

from regional_containment_preflight import report as containment_report
from regional_metadata_90 import size, HOST, PATH, PBF_CAP, MD5_CAP
from regional_real_scan import PIN, Passes, run, CAP
from regional_real_supervisor import copy_exact

SETUP_SECONDS = 360
WORK_SECONDS = 960
CLEANUP_SECONDS = 180
BASE = "https://" + HOST


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if fp is not None:
            fp.close()
        raise ValueError("redirect_rejected")


def opener():
    # Match the reviewed #93 transport policy: unauthenticated runner HTTPS
    # proxy only, if present; no arbitrary URL, proxy credentials or fallback.
    value = urllib.request.getproxies().get("https")
    proxies = {}
    if value:
        parsed = urllib.parse.urlsplit(value)
        if (parsed.scheme != "http" or not parsed.hostname or parsed.username is not None
                or parsed.password is not None or parsed.path not in ("", "/")
                or parsed.query or parsed.fragment or any(c.isspace() for c in value)
                or (parsed.port is not None and not 1 <= parsed.port <= 65535)):
            raise ValueError("proxy_scope")
        proxies["https"] = value
    return urllib.request.build_opener(urllib.request.ProxyHandler(proxies), NoRedirect())


def opened(transport, method, path, cap, check):
    if (method, path, cap) not in (("HEAD", PATH, PBF_CAP),
                                  ("GET", PATH + ".md5", MD5_CAP),
                                  ("GET", PATH, PIN.length)):
        raise ValueError("request_scope")
    check()
    url = BASE + path
    request = urllib.request.Request(url, method=method, headers={
        "Accept-Encoding": "identity", "Connection": "close",
        "User-Agent": "IndiaRailwayAtlas-regional-real/1.0"})
    try:
        response = transport.open(request, timeout=12)
    except urllib.error.HTTPError as exc:
        exc.close()
        raise ValueError("http_status") from None
    try:
        if response.geturl() != url:
            raise ValueError("request_scope")
        n = size(response, cap)
        check()
        return response, n
    except BaseException:
        response.close()
        raise


def revalidate(transport, check):
    response, length = opened(transport, "HEAD", PATH, PBF_CAP, check)
    response.close()
    if length != PIN.length:
        raise ValueError("metadata_length_changed")
    response, n = opened(transport, "GET", PATH + ".md5", MD5_CAP, check)
    with response:
        raw = response.read(n)
        if len(raw) != n or response.read(1):
            raise ValueError("checksum_length")
    match = re.fullmatch(rb"([0-9a-fA-F]{32}) [ *]" +
                         re.escape(PIN.name.encode()) + rb"\r?\n?", raw)
    if not match or match.group(1).decode("ascii").lower() != PIN.md5:
        raise ValueError("metadata_digest_changed")
    check()


def acquire(transport, scratch, check):
    source = scratch / PIN.name
    response, length = opened(transport, "GET", PATH, PIN.length, check)
    try:
        if length != PIN.length:
            raise ValueError("transfer_length_changed")
        with source.open("xb") as output:
            identity = copy_exact(response, output, PIN, check)
        check()
        return source, identity
    finally:
        response.close()
        # All scratch (including any incomplete file) belongs to the host
        # launcher; only verified removal of the entire mount proves cleanup.


def emit(value):
    payload = json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(",", ":"), allow_nan=False)
    if len(payload.encode("ascii")) > CAP:
        raise ValueError("report_cap")
    print(payload, flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--job-start", type=float, required=True)
    parser.add_argument("--scratch", type=Path, required=True)
    parser.add_argument("--commit", required=True)
    parser.add_argument("--memory-ceiling", type=int, required=True)
    parser.add_argument("--scratch-ceiling", type=int, required=True)
    parser.add_argument("--pids-ceiling", type=int, required=True)
    args = parser.parse_args()
    passes = None
    stage = "preflight"
    try:
        if not re.fullmatch("[0-9a-f]{40}", args.commit):
            raise ValueError("commit")
        now = time.monotonic()
        if not math.isfinite(args.job_start) or not 0 <= now - args.job_start < SETUP_SECONDS:
            raise ValueError("setup_deadline")
        deadline = args.job_start + SETUP_SECONDS + WORK_SECONDS
        scratch = args.scratch
        if min(args.memory_ceiling, args.scratch_ceiling, args.pids_ceiling) <= 0:
            raise ValueError("ceilings")
        observation = containment_report(str(scratch), args.memory_ceiling,
                                         args.scratch_ceiling, args.pids_ceiling)
        emit(observation)
        if observation["blockers"] or any(scratch.iterdir()):
            raise ValueError("containment_or_scratch")
        # The host must verify cgroup and mount identity independently and
        # release this already-contained worker before setup deadline. This
        # handshake is not proof by itself or a substitute for launcher review.
        if sys.stdin.readline(100) != "REVIEWED_HOST_RELEASE " + args.commit + "\n":
            raise ValueError("host_release_missing")
        if time.monotonic() >= args.job_start + SETUP_SECONDS:
            raise TimeoutError("setup_deadline")
        # No fresh phase allowance: work is limited to 16 minutes, and unused
        # setup does not enlarge that allowance. Always preserve cleanup reserve.
        deadline = min(deadline, time.monotonic() + WORK_SECONDS)
        passes = Passes(deadline)
        stage = "metadata"
        transport = opener()
        revalidate(transport, passes.check)
        stage = "transfer"
        source, transferred = acquire(transport, scratch, passes.check)
        stage = "scan"
        evidence = run(source, deadline, passes)
        if any(transferred[key] != evidence["source"][key] for key in ("bytes", "md5", "sha256")):
            raise ValueError("transfer_scan_identity")
        evidence.update({"candidateCommit": args.commit,
                         "metadataRevalidated": True,
                         "transferFraming": "exact-content-length-no-transfer-encoding",
                         "pbfBodyBytesRead": transferred["bytes"],
                         "workDeadlineMonotonic": deadline,
                         "cleanupDeadlineMonotonic": args.job_start + SETUP_SECONDS + WORK_SECONDS + CLEANUP_SECONDS,
                         "requiresOuterCleanupEvidence": True})
        emit(evidence)
        return 0
    except Exception as exc:
        # Report only scoped machine-readable reasons, never raw URL/proxy
        # values or tracebacks from live requests.
        code = str(exc)
        failure = {"failureType": type(exc).__name__}
        if isinstance(exc, (ValueError, TimeoutError)) and re.fullmatch(r"[a-z][a-z0-9_]{0,79}", code):
            failure["failureCode"] = code
        if isinstance(exc, urllib.error.URLError):
            failure["networkReasonType"] = type(exc.reason).__name__
            if isinstance(exc.reason, OSError):
                failure["networkErrno"] = exc.reason.errno
        elif isinstance(exc, OSError):
            failure["errno"] = exc.errno
        emit({"schema": "regional-real-worker-v1", "status": "incomplete",
              "stage": stage, **failure,
              "passes": passes.evidence() if passes else None,
              "qualifiedCases": 0, "automaticRoutingCredit": 0,
              "requiresOuterCleanupEvidence": True})
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
