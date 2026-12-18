"""Capability-only host helpers for the regional gate, never a transfer launcher.

No real-worker release is emitted here. The caller must separately enforce the
absolute job deadline, run imported fixture controls, and fail closed if create
or start completion is uncertain. Host mount observation has no fallback.
"""
import json
import os
from pathlib import Path
import re
import tempfile
import time

from regional_real_host import (
    MEMORY, SCRATCH, PIDS, SHM, cgroup, docker, floors, inspect_state,
    mounts, read, sample, left, failure,
)

LABEL = "atlas.regional.job"
SCHEMA = "regional-capability-identity-v2"
OP_STATES = {"never-attempted", "uncertain", "acknowledged"}
NAME = re.compile(r"atlas-capability-[0-9a-f]{32}")
CID = re.compile(r"[0-9a-f]{64}")
IMAGE = re.compile(r"sha256:[0-9a-f]{64}")


def require_name(name):
    if not isinstance(name, str) or not NAME.fullmatch(name):
        raise ValueError("capability_name")
    return name


def validate_identity(state):
    if (not isinstance(state, dict) or state.get("schema") != SCHEMA
            or state.get("createState") not in OP_STATES
            or state.get("startState") not in OP_STATES):
        raise ValueError("identity_schema")
    require_name(state.get("name"))
    cid = state.get("containerId")
    pid = state.get("pid")
    cg = state.get("cgroup")
    if cid is not None and (not isinstance(cid, str) or not CID.fullmatch(cid)):
        raise ValueError("identity_container")
    if state["createState"] == "acknowledged" and cid is None:
        raise ValueError("identity_create_ack")
    if state["createState"] == "never-attempted" and cid is not None:
        raise ValueError("identity_unattempted_create")
    if state["startState"] != "never-attempted" and state["createState"] != "acknowledged":
        raise ValueError("identity_start_before_create")
    if (pid is None) != (cg is None):
        raise ValueError("identity_cgroup_pair")
    if cg is not None:
        if state["startState"] == "never-attempted":
            raise ValueError("identity_unattempted_start")
        if (cid is None or not isinstance(pid, int) or isinstance(pid, bool)
                or pid <= 0 or not isinstance(cg, str)):
            raise ValueError("identity_pid")
        p = Path(cg)
        if (not p.is_absolute() or not p.is_relative_to("/sys/fs/cgroup")
                or ".." in p.parts or cid not in p.parts[-1]):
            raise ValueError("identity_cgroup_scope")
    return state


def atomic_identity(path, state):
    """Publish complete local state before any capability control is released."""
    validate_identity(state)
    path = Path(path)
    if path.parent.stat().st_mode & 0o077:
        raise ValueError("identity_directory_not_private")
    fd, temporary = tempfile.mkstemp(prefix=".identity-", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="ascii") as stream:
            json.dump(state, stream, ensure_ascii=True, sort_keys=True,
                      separators=(",", ":"), allow_nan=False)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
        directory = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
    finally:
        Path(temporary).unlink(missing_ok=True)


def owned_inventory(name, deadline):
    """Only an exact name AND unique label AND valid ID are eligible."""
    require_name(name)
    rows = docker(["container", "ls", "-a", "--no-trunc", "--filter",
                   "label=" + LABEL + "=" + name,
                   "--format", "{{.ID}} {{.Names}}"], deadline)
    found = []
    for row in rows.decode("ascii").splitlines():
        fields = row.split()
        if len(fields) != 2 or not CID.fullmatch(fields[0]) or fields[1] != name:
            raise ValueError("owned_inventory_mismatch")
        found.append(fields[0])
    if len(found) > 1:
        raise ValueError("owned_inventory_ambiguous")
    return found


def require_owned(cid, name, deadline):
    require_name(name)
    if not CID.fullmatch(cid):
        raise ValueError("owned_id")
    info = inspect_state(cid, deadline)
    if (info.get("Name") != "/" + name
            or (info["Config"].get("Labels") or {}).get(LABEL) != name):
        raise ValueError("owned_identity_mismatch")
    return info


def verify_containment(state, image, repo, path, deadline):
    """Independently inspect the running *network-disabled* capability worker.

    Persist the verified cgroup before namespace/mount checks so a failure
    cannot erase cleanup identity. Never authorize a real transfer.
    """
    validate_identity(state)
    if (state["createState"] != "acknowledged" or state["startState"] != "acknowledged"
            or not IMAGE.fullmatch(image)):
        raise ValueError("capability_inputs")
    cid, name = state["containerId"], state["name"]
    info = require_owned(cid, name, deadline)
    cfg, hc, runtime = info["Config"], info["HostConfig"], info["State"]
    if not runtime["Running"] or runtime["Pid"] <= 0:
        raise ValueError("capability_not_running")
    pid = runtime["Pid"]
    cg = cgroup(pid, cid)
    state = dict(state, pid=pid, cgroup=str(cg))
    atomic_identity(path, state)
    if (info["Image"] != image or cfg["User"] != "65532:65532"
            or hc["NetworkMode"] != "none"
            or set((info["NetworkSettings"].get("Networks") or {})) != {"none"}
            or not hc["ReadonlyRootfs"] or hc["Privileged"]
            or hc.get("CapAdd") or set(hc.get("CapDrop") or []) != {"ALL"}
            or not any(x in ("no-new-privileges", "no-new-privileges:true")
                       for x in hc.get("SecurityOpt") or [])
            or hc["Memory"] != MEMORY or hc["MemorySwap"] != MEMORY
            or hc["PidsLimit"] != PIDS or hc["ShmSize"] != SHM
            or hc["RestartPolicy"]["Name"] not in ("", "no")
            or hc["LogConfig"]["Type"] != "none" or hc.get("PidMode")
            or hc["IpcMode"] != "private" or hc.get("Devices")
            or hc.get("DeviceRequests") or hc.get("Binds") or hc.get("VolumesFrom")):
        raise ValueError("capability_inspect_controls")
    bindings = [m for m in info["Mounts"] if m["Type"] != "tmpfs"]
    if (len(bindings) != 1 or bindings[0]["Type"] != "bind"
            or bindings[0]["Destination"] != "/repo" or bindings[0]["RW"]
            or Path(bindings[0]["Source"]).resolve() != Path(repo).resolve()):
        raise ValueError("capability_bind_scope")
    status = dict(s.split(":", 1) for s in read(f"/proc/{pid}/status").splitlines() if ":" in s)
    if (status["NoNewPrivs"].strip() != "1" or int(status["CapEff"], 16)
            or status["Uid"].split()[1] == "0"):
        raise ValueError("capability_privileges")
    if os.readlink(f"/proc/{pid}/ns/time") != os.readlink("/proc/self/ns/time"):
        raise ValueError("capability_clock_namespace")
    capacities = mounts(pid)
    return {"identity": state, "networkMode": "none", "mountCapacities": capacities,
            "lastLiveSample": sample(cg), "floors": floors(repo),
            "transferAuthorized": False, "qualifiedCases": 0,
            "automaticRoutingCredit": 0}


def cleanup_owned(state, deadline):
    """Target only this job's owned container; never assert uncertain create.

    Caller must terminate/reap its Docker client before invoking. Recheck the
    exact scoped label across a quiet interval. A client timeout is *not*
    proof that the daemon cannot finish a late create/start; report incomplete
    when create was unacknowledged even if all observations are empty.
    """
    validate_identity(state)
    name = state["name"]
    known = state.get("containerId")
    cg = Path(state["cgroup"]) if state.get("cgroup") else None
    observed = set()
    errors = []
    unexpected_running = False
    for _ in range(3):
        left(deadline)
        for cid in owned_inventory(name, deadline):
            if known is not None and cid != known:
                raise ValueError("cleanup_unexpected_id")
            info = require_owned(cid, name, deadline)
            observed.add(cid)
            runtime = info["State"]
            if runtime["Running"] and state["startState"] == "never-attempted":
                unexpected_running = True
            if runtime["Running"] and cg is None:
                try:
                    cg = cgroup(runtime["Pid"], cid)
                except Exception as exc:
                    # Ownership was verified independently. Failure to observe
                    # cgroup must not prevent removing this owned container.
                    errors.append({"stage": "cleanup_cgroup_discovery", **failure(exc)})
            for action in (["container", "kill", cid],
                           ["container", "rm", "--force", cid]):
                try:
                    docker(action, deadline)
                except Exception as exc:
                    errors.append({"stage": "cleanup_" + action[1], **failure(exc)})
        time.sleep(min(1, left(deadline, 1)))
    absent = not owned_inventory(name, deadline)
    # An acknowledged ID must also be absent from the global inventory,
    # guarding against a changed label on a still-existing container.
    if known:
        all_ids = docker(["container", "ls", "-a", "--no-trunc",
                          "--format", "{{.ID}}"], deadline).decode("ascii").splitlines()
        absent = absent and known not in all_ids
    cg_absent = cg_empty = False
    if cg is not None:
        try:
            cg.stat()
        except FileNotFoundError:
            cg_absent = True
        except OSError as exc:
            errors.append({"stage": "cleanup_cgroup_stat", **failure(exc)})
        else:
            try:
                cg_empty = "populated 0" in read(cg / "cgroup.events").splitlines()
            except OSError as exc:
                errors.append({"stage": "cleanup_cgroup_events", **failure(exc)})
    late_create = state["createState"] == "uncertain"
    late_start = state["startState"] == "uncertain"
    never_started = state["startState"] == "never-attempted" and cg is None
    if unexpected_running:
        errors.append({"stage": "cleanup_unexpected_running_state"})
    return {"ownedContainerAbsent": absent, "cgroupIdentified": cg is not None,
            "identifiedCgroupAbsent": cg_absent, "identifiedCgroupUnpopulated": cg_empty,
            "observedContainerIds": sorted(observed), "errors": errors,
            "createState": state["createState"], "startState": state["startState"],
            "lateCreateRiskUnresolved": late_create, "lateStartRiskUnresolved": late_start,
            "status": "observed-cleanup" if absent and not errors and not late_create
            and not late_start and (cg_absent or cg_empty or never_started) else "incomplete",
            "transferAuthorized": False}
