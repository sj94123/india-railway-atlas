"""Capability-only host helpers for the regional gate, never a transfer launcher.

No real-worker release is emitted here. The caller must separately enforce the
absolute job deadline, run imported fixture controls, and fail closed if create
or start completion is uncertain. Host mount observation has no fallback.
"""
import argparse
import json
import os
from pathlib import Path
import re
import selectors
import signal
import subprocess
import sys
import tempfile
import time
import uuid

from regional_real_host import (
    MEMORY, SCRATCH, PIDS, SHM, cgroup, docker, floors, inspect_state,
    mounts, read, sample, left, failure, worker_arguments, SETUP, WORK, CLEANUP, CAP,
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
    state = dict(state, stage="host_cgroup_discovery")
    atomic_identity(path, state)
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
    state["stage"] = "host_process_privileges"
    atomic_identity(path, state)
    status = dict(s.split(":", 1) for s in read(f"/proc/{pid}/status").splitlines() if ":" in s)
    if (status["NoNewPrivs"].strip() != "1" or int(status["CapEff"], 16)
            or status["Uid"].split()[1] == "0"):
        raise ValueError("capability_privileges")
    state["stage"] = "host_clock_namespace"
    atomic_identity(path, state)
    if os.readlink(f"/proc/{pid}/ns/time") != os.readlink("/proc/self/ns/time"):
        raise ValueError("capability_clock_namespace")
    state["stage"] = "host_mountinfo_and_statvfs"
    atomic_identity(path, state)
    capacities = mounts(pid)
    state["stage"] = "host_cgroup_sample"
    atomic_identity(path, state)
    return {"identity": state, "networkMode": "none", "mountCapacities": capacities,
            "lastLiveSample": sample(cg), "floors": floors(repo),
            "transferAuthorized": False, "qualifiedCases": 0,
            "automaticRoutingCredit": 0}


def cleanup_owned(state, deadline):
    """Target only this job's owned container; never assert uncertain create.

    Caller should terminate/reap its Docker client before invoking; if that
    fails, independently scoped removal is still attempted but cannot pass.
    Recheck the exact scoped label across a quiet interval. A client timeout is *not*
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
            actions = [["container", "rm", "--force", cid]]
            if runtime["Running"]:
                actions.insert(0, ["container", "kill", cid])
            for action in actions:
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


# Capability-only executable path. All children run network-disabled; none is
# supplied the real-worker release token. An outer process supervises the
# launcher group and does not treat an interrupted Docker operation as an ack.
CASES = ("wrong-token", "missing-token", "watchdog", "cgroup-fault", "fixture")
REPORT_SCHEMA = "regional-capability-gate-v1"
FIXTURE_CODE = r'''
import json, os, subprocess, sys
sys.path.insert(0, "/repo/tools")
from regional_containment_preflight import report
obs = report("/scratch", 6*1024**3, 2*1024**3, 128)
print(json.dumps(obs), flush=True)
if obs["blockers"] or sys.stdin.readline(100) != "CAPABILITY_FIXTURE_ONLY\n":
    sys.exit(2)
for path in ("/repo/tests/test_filter_railway.py",
             "/repo/tools/test_regional_scanner_91.py",
             "/repo/tests/test_regional_fixture_93.py"):
    subprocess.run([sys.executable, path, "-v"], check=True, timeout=75,
                   cwd="/scratch", env=dict(os.environ, TMPDIR="/scratch"))
print(json.dumps({"schema":"regional-capability-fixture-v1","status":"passed",
                  "transferAuthorized":False}), flush=True)
'''


def bounded_output(proc, deadline, initial=b"", first_line=False):
    data = bytearray(initial)
    with selectors.DefaultSelector() as sel:
        sel.register(proc.stdout, selectors.EVENT_READ)
        while True:
            if first_line and b"\n" in data:
                first, _, tail = bytes(data).partition(b"\n")
                return first, tail
            if not sel.select(min(0.5, left(deadline))):
                continue
            chunk = os.read(proc.stdout.fileno(), min(4096, CAP - len(data) + 1))
            if not chunk:
                if first_line:
                    raise ValueError("worker_early_exit")
                return bytes(data)
            data.extend(chunk)
            if len(data) > CAP:
                raise ValueError("worker_output_cap")


def scoped_failure(exc):
    result = failure(exc)
    path = getattr(exc, "filename", None)
    if isinstance(path, str) and re.fullmatch(r"/proc/(?:[0-9]+|self)/(?:root/[^\s]*|mountinfo|status|cgroup|ns/time)", path):
        result["failedProcPath"] = path
    return result


def emit(value):
    payload = json.dumps(value, sort_keys=True, ensure_ascii=True, allow_nan=False)
    if len(payload) > CAP:
        raise ValueError("capability_report_cap")
    print(payload, flush=True)


def atomic_json(path, value):
    # This is a private runner-local marker, not a credential or artifact.
    path = Path(path)
    fd, temporary = tempfile.mkstemp(prefix=".marker-", dir=path.parent)
    try:
        with os.fdopen(fd, "w") as stream:
            json.dump(value, stream, allow_nan=False)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        Path(temporary).unlink(missing_ok=True)


def proc_identity(pid):
    # /proc/PID/stat comm may contain spaces and parentheses.
    fields = read(f"/proc/{pid}/stat").rsplit(")", 1)[1].split()
    return {"pid": pid, "pgid": int(fields[2]), "session": int(fields[3]),
            "startTicks": int(fields[19])}


def stop_group(journal, deadline):
    pid = journal["pid"]
    if journal["pgid"] != pid or journal["session"] != pid or pid <= 1:
        raise ValueError("launcher_group_identity")
    try:
        live = proc_identity(pid)
    except FileNotFoundError:
        live = None
    if live is not None:
        if live != journal:
            raise ValueError("launcher_pid_reused")
        os.killpg(pid, signal.SIGKILL)
    # A vanished group leader alone is not proof of client termination.
    while True:
        members = []
        for entry in Path("/proc").iterdir():
            if not entry.name.isdigit():
                continue
            try:
                other = proc_identity(int(entry.name))
            except (FileNotFoundError, ProcessLookupError):
                continue
            if other["pgid"] == pid or other["session"] == pid:
                # Zombies cannot make further daemon requests.
                try:
                    fields = read(f"/proc/{entry.name}/stat").rsplit(")", 1)[1].split()
                except (FileNotFoundError, ProcessLookupError):
                    continue
                if fields[0] != "Z":
                    members.append(other["pid"])
        if not members:
            return
        if live is None:
            raise ValueError("launcher_group_orphaned")
        time.sleep(min(0.1, left(deadline)))


def case_deadlines(case, job_start, case_start):
    work_end = job_start + SETUP + WORK
    if not job_start <= case_start < work_end or case not in CASES:
        raise ValueError("capability_case_clock")
    end = min(work_end, case_start + (205 if case == "fixture" else 55))
    return end, min(work_end, end + 30)


def capability_worker_arguments(repo, sha, image, job_start, case_start, name):
    case_deadlines("wrong-token", job_start, case_start)
    args = worker_arguments(repo, sha, image, case_start, name)
    args[args.index("--network") + 1] = "none"
    return args


def live_case(case, directory, repo, sha, image, job_start, case_start):
    path = directory / "identity.json"
    stage = "initial"
    client = None
    control_end, _ = case_deadlines(case, job_start, case_start)
    state = {"schema": SCHEMA, "name": "atlas-capability-" + uuid.uuid4().hex,
             "createState": "never-attempted", "startState": "never-attempted"}
    try:
        # Wait until the separate supervising process has recorded our exact
        # PID/session/start identity. No Docker calls before that handshake.
        while not (directory / "launcher.json").is_file():
            time.sleep(min(0.05, left(control_end)))
        if json.loads((directory / "launcher.json").read_text()) != proc_identity(os.getpid()):
            raise ValueError("launcher_journal_mismatch")
        atomic_identity(path, state)
        stage = "host_floors_before_create"
        floors(repo)
        args = capability_worker_arguments(repo, sha, image, job_start, case_start, state["name"])
        if case == "fixture":
            args = args[:args.index(image)] + [image, "/opt/atlas/bin/python", "-u", "-c", FIXTURE_CODE]
        stage = "docker_create"
        state["createState"] = "uncertain"
        atomic_identity(path, state)
        cid = docker(args, control_end).decode("ascii").strip()
        if not CID.fullmatch(cid):
            raise ValueError("container_id")
        state.update(containerId=cid, createState="acknowledged")
        atomic_identity(path, state)
        stage = "host_floors_before_start"
        floors(repo)
        stage = "docker_start"
        state["startState"] = "uncertain"
        atomic_identity(path, state)
        client = subprocess.Popen(["docker", "container", "start", "-ai", cid],
                                  stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                  stderr=subprocess.STDOUT)
        stage = "worker_preflight_line"
        first, tail = bounded_output(client, min(control_end, time.monotonic()+25), first_line=True)
        obs = json.loads(first)
        stage = "start_ack_inspection"
        info = require_owned(cid, state["name"], control_end)
        if not info["State"]["Running"] or info["State"]["Pid"] <= 0:
            raise ValueError("start_unacknowledged")
        state["startState"] = "acknowledged"
        atomic_identity(path, state)
        if (tail or obs.get("schema") != "regional-containment-observation-v1"
                or obs.get("status") != "observations-only" or obs.get("blockers")
                or obs.get("transferAuthorized") is not False):
            emit({"case":case, "status":"incomplete", "stage":"worker_preflight",
                  "workerObservation":obs})
            return 2
        if case == "cgroup-fault":
            # Deliberately inject a discovery error AFTER ownership and start
            # are known, BEFORE saving cgroup identity; outer cleanup must
            # independently rediscover and remove. Not a real procfs denial.
            atomic_json(directory / "ready.json",
                        {"case":case, "stage":"injected_cgroup_discovery", "errno":13,
                         "injected":True,"transferAuthorized":False})
            # Preserve the live worker for the supervisor to identify its
            # cgroup independently. No token can be sent in this path.
            while True:
                time.sleep(min(0.5, left(control_end)))
        stage = "host_containment"
        host = verify_containment(state, image, repo, path, control_end)
        if case == "watchdog":
            atomic_json(directory / "ready.json", host)
            # No token or normal exit: external watchdog must kill our group.
            while True:
                time.sleep(min(0.5, left(control_end)))
        stage = "control_input"
        if case == "fixture":
            client.stdin.write(b"CAPABILITY_FIXTURE_ONLY\n")
        elif case == "wrong-token":
            client.stdin.write(b"INVALID_CAPABILITY_TOKEN\n")
        client.stdin.close()
        stage = "control_report"
        raw = bounded_output(client, min(control_end, time.monotonic() + (180 if case == "fixture" else 20)))
        exit_code = client.wait(timeout=left(control_end))
        final = json.loads(raw.splitlines()[-1])
        runtime = require_owned(cid, state["name"], control_end)["State"]
        if runtime["Running"] or runtime["OOMKilled"] or runtime["Dead"]:
            raise ValueError("control_runtime")
        if case == "fixture":
            if (exit_code != 0 or runtime["ExitCode"] != 0 or final !=
                    {"schema":"regional-capability-fixture-v1","status":"passed","transferAuthorized":False}):
                raise ValueError("fixture_control_report")
        elif (exit_code != 2 or runtime["ExitCode"] != 2 or len(raw.splitlines()) != 1
              or final.get("schema") != "regional-real-worker-v1"
              or final.get("status") != "incomplete" or final.get("stage") != "preflight"
              or final.get("failureCode") != "host_release_missing"
              or final.get("qualifiedCases") != 0 or final.get("automaticRoutingCredit") != 0):
            raise ValueError("wrong_or_missing_token_not_rejected")
        emit({"case":case,"status":"passed","host":host,"worker":final,
              "transferAuthorized":False})
        return 0
    except Exception as exc:
        if stage == "host_containment" and path.is_file():
            stage = json.loads(path.read_text()).get("stage", stage)
        emit({"case":case,"status":"incomplete","stage":stage,**scoped_failure(exc),
              "transferAuthorized":False})
        return 2
    finally:
        if client is not None:
            if client.poll() is None:
                client.kill()
                client.wait(timeout=2)
            if not client.stdin.closed:
                client.stdin.close()
            client.stdout.close()


def cleanup_case(directory, deadline):
    journal_path = directory / "launcher.json"
    fault_path = directory / "launcher-cleanup-fault.json"
    group_error = None
    if journal_path.is_file():
        try:
            stop_group(json.loads(journal_path.read_text()),
                       min(deadline, time.monotonic() + 5))
        except Exception as exc:
            group_error = failure(exc)
            try:
                atomic_json(fault_path, group_error)
            except Exception as journal_exc:
                group_error["journalError"] = failure(journal_exc)
    if fault_path.is_file() and group_error is None:
        group_error = json.loads(fault_path.read_text())
    identity_path = directory / "identity.json"
    try:
        if identity_path.is_file():
            result = cleanup_owned(json.loads(identity_path.read_text()), deadline)
        else:
            result = {"status":"not-attempted","transferAuthorized":False}
    except Exception as exc:
        result = {"status":"incomplete","containerCleanupError":failure(exc),
                  "transferAuthorized":False}
    if group_error is not None:
        result.update(status="incomplete", launcherCleanupError=group_error)
    return result


def supervise_case(case, root, repo, sha, image, job_start):
    directory = root / case
    directory.mkdir(mode=0o700)
    proc = None
    killed_by_watchdog = False
    recovered_fault = None
    result = {"case":case, "status":"incomplete"}
    case_start = time.monotonic()
    end, cleanup_end = case_deadlines(case, job_start, case_start)
    try:
        with (directory / "launcher.log").open("xb") as log:
            proc = subprocess.Popen([sys.executable, __file__, "child", str(root), str(repo),
                                     sha, str(job_start), case, image, str(case_start)],
                                    stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
                                    start_new_session=True)
            journal = proc_identity(proc.pid)
            if journal["pgid"] != proc.pid or journal["session"] != proc.pid:
                raise ValueError("launcher_group_not_isolated")
            atomic_json(directory / "launcher.json", journal)
            while proc.poll() is None:
                if case in ("watchdog", "cgroup-fault") and (directory / "ready.json").is_file():
                    # The simulated observation-failure case must preserve
                    # independently identified live cgroup evidence BEFORE
                    # terminating the attached client's process group.
                    if case == "cgroup-fault":
                        recovered_fault = json.loads((directory / "ready.json").read_text())
                        if recovered_fault != {"case":case,"stage":"injected_cgroup_discovery",
                                               "errno":13,"injected":True,"transferAuthorized":False}:
                            raise ValueError("fault_marker_identity")
                        path = directory / "identity.json"
                        identity = validate_identity(json.loads(path.read_text()))
                        if identity["startState"] != "acknowledged" or identity.get("cgroup"):
                            raise ValueError("fault_identity_state")
                        cid = identity["containerId"]
                        info = require_owned(cid, identity["name"], end)
                        if (not info["State"]["Running"] or info["Image"] != image
                                or info["HostConfig"]["NetworkMode"] != "none"):
                            raise ValueError("fault_runtime_identity")
                        pid = info["State"]["Pid"]
                        cg = cgroup(pid, cid)
                        atomic_identity(path, dict(identity, pid=pid, cgroup=str(cg)))
                    # Independent watchdog negative control: expire the waiting
                    # launcher, including its attached Docker client.
                    time.sleep(min(0.25, left(end)))
                    if proc.poll() is not None:
                        raise ValueError("watchdog_worker_exited_early")
                    stop_group(journal, min(end, time.monotonic() + 5))
                    killed_by_watchdog = True
                    break
                time.sleep(min(0.1, left(end)))
            if killed_by_watchdog:
                if proc.wait(timeout=left(end)) != -signal.SIGKILL:
                    raise ValueError("watchdog_exit")
                result = {"case":case,"status":"passed","watchdogTerminatedLauncher":True,
                          "transferAuthorized":False}
                if case == "cgroup-fault":
                    result["injectedFault"] = recovered_fault
                    result["outerCgroupRecovered"] = True
                else:
                    result["host"] = json.loads((directory / "ready.json").read_text())
            else:
                with (directory / "launcher.log").open("rb") as logread:
                    raw = logread.read(CAP+1)
                if len(raw) > CAP:
                    raise ValueError("launcher_report_cap")
                result = json.loads(raw)
                if result.get("case") != case:
                    raise ValueError("launcher_case_identity")
                if (proc.returncode != 0 or result.get("status") != "passed"
                        or result.get("transferAuthorized") is not False
                        or case in ("watchdog", "cgroup-fault")):
                    result["status"] = "incomplete"
    except Exception as exc:
        result = {"case":case,"status":"incomplete","stage":"outer_watchdog",**failure(exc)}
    finally:
        cleanup_end = min(cleanup_end, time.monotonic() + 30)
        try:
            # No Docker calls are possible before the launcher handshake.
            if proc is not None and proc.poll() is None and not (directory / "launcher.json").is_file():
                try:
                    proc.kill()
                    proc.wait(timeout=left(cleanup_end))
                except Exception as exc:
                    atomic_json(directory / "launcher-cleanup-fault.json", failure(exc))
            evidence = cleanup_case(directory, cleanup_end)
            result["cleanup"] = evidence
            if proc is not None:
                try:
                    proc.wait(timeout=left(cleanup_end))
                except Exception as exc:
                    evidence.update(status="incomplete", launcherReapError=failure(exc))
                    atomic_json(directory / "launcher-cleanup-fault.json", failure(exc))
            if evidence.get("status") != "observed-cleanup":
                result["status"] = "incomplete"
        except Exception as exc:
            result["cleanup"] = {"status":"incomplete",**failure(exc)}
            result["status"] = "incomplete"
    return result


def main():
    parser = argparse.ArgumentParser(description="Network-none capability-only gate")
    parser.add_argument("mode", choices=("supervise", "child", "cleanup"))
    parser.add_argument("root", type=Path)
    parser.add_argument("repo", type=Path)
    parser.add_argument("sha")
    parser.add_argument("job_start", type=float)
    parser.add_argument("case", nargs="?", choices=CASES)
    parser.add_argument("image", nargs="?")
    parser.add_argument("case_start", nargs="?", type=float)
    args = parser.parse_args()
    root = args.root.resolve(strict=True)
    repo = args.repo.resolve(strict=True)
    if (not re.fullmatch(r"[0-9a-f]{40}", args.sha) or root.stat().st_mode & 0o077
            or repo != root / "source" or not repo.is_dir()
            or any(c in str(repo) for c in (",", "\n", "\r"))
            or not root.is_relative_to(Path(os.environ["RUNNER_TEMP"]).resolve())
            or root.name != "atlas-capability-"+os.environ["GITHUB_RUN_ID"]+"-"+os.environ["GITHUB_RUN_ATTEMPT"]):
        raise ValueError("capability_cli_scope")
    if args.mode == "child":
        if not args.case or not IMAGE.fullmatch(args.image or "") or args.case_start is None:
            raise ValueError("capability_child_inputs")
        if args.case_start > time.monotonic():
            raise ValueError("capability_future_case_clock")
        return live_case(args.case, root / args.case, repo, args.sha, args.image,
                         args.job_start, args.case_start)
    if args.mode == "cleanup":
        reports = {}
        for case in CASES:
            if (root / case).is_dir():
                try:
                    reports[case] = cleanup_case(root / case, args.job_start+SETUP+WORK+CLEANUP)
                except Exception as exc:
                    reports[case] = {"status":"incomplete",**failure(exc)}
        emit({"schema":REPORT_SCHEMA,"stage":"always_cleanup","candidateCommit":args.sha,
              "cases":reports,"transferAuthorized":False,"qualifiedCases":0,"automaticRoutingCredit":0})
        return int(any(v["status"] not in ("observed-cleanup","not-attempted") for v in reports.values()))
    report = {"schema":REPORT_SCHEMA,"candidateCommit":args.sha,"status":"incomplete",
              "transferAuthorized":False,"qualifiedCases":0,"automaticRoutingCredit":0,"cases":[]}
    stage = "image_identity"
    try:
        image = (root / "image-id").read_text().strip()
        if not IMAGE.fullmatch(image):
            raise ValueError("capability_image_id")
        inspected = json.loads(docker(["image","inspect",image], args.job_start+SETUP))
        if len(inspected) != 1 or inspected[0]["Id"] != image or inspected[0]["Architecture"] != "amd64":
            raise ValueError("capability_image_inspect")
        report["imageId"] = image
        for case in CASES:
            stage = case
            left(args.job_start+SETUP+WORK)
            result = supervise_case(case, root, repo, args.sha, image, args.job_start)
            report["cases"].append(result)
            if result["status"] != "passed":
                break
        if len(report["cases"]) == len(CASES) and all(x["status"] == "passed" for x in report["cases"]):
            report["status"] = "capability-controls-passed-pending-always-cleanup"
    except Exception as exc:
        report.update(stage=stage, **failure(exc))
    emit(report)
    return int(report["status"] != "capability-controls-passed-pending-always-cleanup")


if __name__ == "__main__":
    raise SystemExit(main())
