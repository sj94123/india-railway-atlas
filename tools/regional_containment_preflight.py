"""Read-only containment capability report; never authorizes transfer.

Run inside the proposed worker, before network access. Observing controls is
necessary, not sufficient: outer watchdog, descendant kill, writable-mount
isolation and cleanup must be independently established by the launcher.
"""
import argparse
import json
import os
from pathlib import Path
import re
import stat

GIB = 1024 ** 3


def read(path):
    try:
        return Path(path).read_text(encoding="ascii").strip()
    except (OSError, UnicodeError):
        return None


def positive_limit(value):
    return int(value) if value and re.fullmatch(r"[1-9][0-9]*", value) else None


def mount_rows():
    rows = []
    for line in (read("/proc/self/mountinfo") or "").splitlines():
        left, sep, right = line.partition(" - ")
        fields, tail = left.split(), right.split()
        if sep and len(fields) >= 6 and len(tail) >= 3:
            decode = lambda s: re.sub(r"\\([0-7]{3})", lambda m: chr(int(m[1], 8)), s)
            rows.append((decode(fields[3]), decode(fields[4]), fields[5], tail[0]))
    return rows


def report(scratch, memory_ceiling, scratch_ceiling, pids_ceiling):
    blocked = []
    rows = mount_rows()
    groups = (read("/proc/self/cgroup") or "").splitlines()
    paths = [x[3:] for x in groups if x.startswith("0::")]
    cg = None
    for root, mount, opts, kind in rows:
        if kind != "cgroup2" or len(paths) != 1:
            continue
        try:
            rel = Path(paths[0]).relative_to(root)
        except ValueError:
            continue
        if ".." in rel.parts:
            continue
        cg = Path(mount) / rel
        break
    memory = positive_limit(read(cg / "memory.max")) if cg else None
    swap = read(cg / "memory.swap.max") if cg else None
    pids = positive_limit(read(cg / "pids.max")) if cg else None
    peak = read(cg / "memory.peak") if cg else None
    events = read(cg / "memory.events") if cg else None
    # A namespace-relative "/" may be a container root, not proof of a
    # dedicated worker cgroup. Launcher must bind host-side identity.
    if memory is None or memory > memory_ceiling:
        blocked.append("memory.max_missing_or_excessive")
    if swap != "0":
        blocked.append("memory.swap.max_not_zero")
    if pids is None or pids > pids_ceiling:
        blocked.append("pids.max_missing_or_excessive")
    if positive_limit(peak) is None or not events:
        blocked.append("kernel_peak_or_events_unavailable")
    if not cg or read(cg / "cgroup.events") is None:
        blocked.append("cgroup_events_unavailable")
    if os.geteuid() == 0:
        blocked.append("worker_is_root")
    proc_status = dict(line.split(":", 1) for line in
                       (read("/proc/self/status") or "").splitlines() if ":" in line)
    if proc_status.get("NoNewPrivs", "").strip() != "1":
        blocked.append("no_new_privs_not_set")
    cap = proc_status.get("CapEff", "").strip()
    if not re.fullmatch(r"0+", cap):
        blocked.append("effective_capabilities_not_zero")
    scratch_bytes = None
    try:
        p = Path(scratch)
        if not p.is_absolute() or p.resolve(strict=True) != p or not stat.S_ISDIR(p.stat().st_mode):
            raise ValueError("scratch")
        matches = [r for r in rows if r[1] == str(p)]
        if len(matches) != 1 or matches[0][3] != "tmpfs":
            raise ValueError("scratch_mount")
        v = os.statvfs(p)
        scratch_bytes = v.f_frsize * v.f_blocks
        if not 0 < scratch_bytes <= scratch_ceiling:
            blocked.append("scratch_capacity_outside_limit")
    except (OSError, ValueError, RuntimeError):
        blocked.append("dedicated_tmpfs_not_observed")
    root = [r for r in rows if r[1] == "/"]
    if len(root) != 1 or "ro" not in root[0][2].split(","):
        blocked.append("readonly_root_not_observed")
    return {
        "schema": "regional-containment-observation-v1",
        "status": "blocked" if blocked else "observations-only",
        "transferAuthorized": False,
        "blockers": blocked,
        "limits": {"memoryMax": memory, "swapMax": swap, "pidsMax": pids,
                   "scratchCapacityBytes": scratch_bytes},
        "requiresLauncherProof": ["dedicated-host-cgroup", "aggregate-writable-mount-budget",
                                  "outer-watchdog", "detached-descendant-kill",
                                  "scratch-cleanup", "runner-free-resource-floors"],
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("scratch")
    parser.add_argument("--memory-ceiling", type=int, required=True)
    parser.add_argument("--scratch-ceiling", type=int, required=True)
    parser.add_argument("--pids-ceiling", type=int, required=True)
    args = parser.parse_args()
    if min(args.memory_ceiling, args.scratch_ceiling, args.pids_ceiling) <= 0:
        parser.error("ceilings must be positive")
    result = report(args.scratch, args.memory_ceiling, args.scratch_ceiling, args.pids_ceiling)
    print(json.dumps(result, sort_keys=True))
    # Never use a successful observation as a green light for a download.
    raise SystemExit(2 if result["blockers"] else 0)
