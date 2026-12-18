"""Host-side regional containment draft. Not an approved dispatch entry point.

An outer setup wrapper must verify runner eligibility, dependency closure,
reviewed SHA, regression and negative controls, and enforce independent
deadlines. This module does not build/pull an image or authorize acquisition.
"""
import json
import os
from pathlib import Path
import re
import selectors
import shutil
import stat
import subprocess
import time

GIB = 1024**3
MIB = 1024**2
SETUP, WORK, CLEANUP = 360, 960, 180
# Proposed containment ceilings for review, not measured requirements.
MEMORY, SCRATCH, PIDS, SHM = 6*GIB, 2*GIB, 128, 16*MIB
CAP = 64*1024


def left(deadline, cap=8):
    seconds = min(cap, deadline-time.monotonic())
    if seconds <= 0:
        raise TimeoutError("host_deadline")
    return seconds


def cmd(args, deadline):
    """Bound client duration and output; daemon cleanup remains separate."""
    end = min(deadline, time.monotonic()+8)
    p = subprocess.Popen(args, stdin=subprocess.DEVNULL,
                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    data = bytearray()
    try:
        with selectors.DefaultSelector() as sel:
            sel.register(p.stdout, selectors.EVENT_READ)
            while True:
                if not sel.select(left(end)):
                    raise TimeoutError("client_timeout")
                chunk = os.read(p.stdout.fileno(), min(4096, CAP-len(data)+1))
                if not chunk:
                    break
                data.extend(chunk)
                if len(data) > CAP:
                    raise ValueError("client_output_cap")
        if p.wait(timeout=left(end)):
            raise ValueError("client_exit")
        return bytes(data)
    finally:
        if p.poll() is None:
            p.kill()
            p.wait(timeout=2)
        p.stdout.close()


def docker(args, deadline):
    return cmd(["docker", *args], deadline)


def read(path):
    return Path(path).read_text(encoding="ascii").strip()


def floors(repo):
    disk = shutil.disk_usage(repo).free
    match = re.search(r"^MemAvailable:\s+(\d+)\s+kB$", read("/proc/meminfo"), re.M)
    if not match:
        raise ValueError("memavailable_missing")
    ram = int(match[1])*1024
    if disk < 8*GIB or ram < 6*GIB:
        raise ValueError("host_resource_floor")
    return {"freeDiskBytes":disk,"availableRamBytes":ram}


def cgroup(pid, cid):
    paths = [s[3:] for s in read(f"/proc/{pid}/cgroup").splitlines() if s.startswith("0::")]
    if len(paths)!=1 or not paths[0].startswith("/") or cid not in paths[0]:
        raise ValueError("host_cgroup_identity")
    cg = (Path("/sys/fs/cgroup")/paths[0].lstrip("/")).resolve(strict=True)
    if not cg.is_relative_to("/sys/fs/cgroup") or cg==Path("/sys/fs/cgroup"):
        raise ValueError("host_cgroup_path")
    if str(pid) not in read(cg/"cgroup.procs").split():
        raise ValueError("host_cgroup_membership")
    return cg


def sample(cg):
    for name, value in (("memory.max",str(MEMORY)),("memory.swap.max","0"),("pids.max",str(PIDS))):
        if read(cg/name)!=value:
            raise ValueError("host_cgroup_limit")
    events = dict(line.split() for line in read(cg/"memory.events").splitlines())
    if int(events["oom"]) or int(events["oom_kill"]):
        raise ValueError("worker_oom")
    return {"memoryCurrent":int(read(cg/"memory.current")),
            "memoryPeakAtSample":int(read(cg/"memory.peak")),
            "pidsCurrent":int(read(cg/"pids.current")), "memoryEvents":events}


def mounts(pid):
    rows = {}
    for line in read(f"/proc/{pid}/mountinfo").splitlines():
        before, sep, after = line.partition(" - ")
        if not sep:
            raise ValueError("host_mountinfo_format")
        fields, tail = before.split(), after.split()
        name = re.sub(r"\\([0-7]{3})",lambda m:chr(int(m[1],8)),fields[4])
        if name in rows:
            raise ValueError("stacked_mount")
        rows[name] = (set(fields[5].split(",")),tail[0])
    for name in ("/","/repo","/sys","/sys/fs/cgroup"):
        if name not in rows or "ro" not in rows[name][0]:
            raise ValueError("readonly_mount_missing")
    observed = {}
    for name, limit in (("/scratch",SCRATCH),("/dev/shm",SHM),("/dev",64*MIB)):
        if name not in rows or rows[name][1]!="tmpfs":
            raise ValueError("tmpfs_missing")
        # Deliberately fail closed if host procfs access is denied; container
        # observations are not independent host mount verification.
        v = os.statvfs(f"/proc/{pid}/root{name}")
        n = v.f_frsize*v.f_blocks
        if not 0<n<=limit:
            raise ValueError("tmpfs_capacity")
        observed[name] = n
    for name,(opts,kind) in rows.items():
        if "rw" not in opts or name in observed:
            continue
        if (name,kind) in (("/proc","proc"),("/dev/pts","devpts"),("/dev/mqueue","mqueue")):
            continue
        if name.startswith("/proc/") and kind=="tmpfs" and stat.S_ISCHR(os.stat(f"/proc/{pid}/root{name}").st_mode):
            continue
        # Includes Docker-injected regular files if not mounted read-only.
        raise ValueError("unexpected_writable_mount")
    return observed


def failure(exc):
    # Never expose arbitrary subprocess output, URLs or environment values.
    code = str(exc)
    result = {"failureType":type(exc).__name__}
    if isinstance(exc,(ValueError,TimeoutError)) and re.fullmatch(r"[a-z][a-z0-9_]{0,79}",code):
        result["failureCode"] = code
    if isinstance(exc,OSError):
        result["errno"] = exc.errno
    return result


def inspect_state(cid, deadline):
    items = json.loads(docker(["container","inspect",cid],deadline))
    if len(items)!=1 or items[0]["Id"]!=cid:
        raise ValueError("inspect_identity")
    return items[0]


def remember_identity(info, cid, identity):
    state = info["State"]
    identity["containerId"] = cid
    pid = state["Pid"]
    if state["Running"] and pid > 0:
        identity["pid"] = pid
        cg = cgroup(pid,cid)
        identity["cgroup"] = str(cg)
    return state


def verify(cid, image, repo, name, identity, deadline):
    info=inspect_state(cid,deadline)
    state=remember_identity(info,cid,identity)
    cfg,hc=info["Config"],info["HostConfig"]
    if (info["Id"]!=cid or info["Image"]!=image or not state["Running"]
        or (cfg.get("Labels") or {}).get("atlas.regional.job")!=name
        or cfg["User"]!="65532:65532" or not hc["ReadonlyRootfs"]
        or hc["Privileged"] or hc.get("CapAdd") or set(hc.get("CapDrop") or [])!={"ALL"}
        or not any(s in ("no-new-privileges","no-new-privileges:true") for s in hc.get("SecurityOpt") or [])
        or hc["Memory"]!=MEMORY or hc["MemorySwap"]!=MEMORY or hc["PidsLimit"]!=PIDS
        or hc["ShmSize"]!=SHM or hc["RestartPolicy"]["Name"] not in ("","no")
        or hc["LogConfig"]["Type"]!="none" or hc["NetworkMode"]!="bridge"
        or hc.get("PidMode") or hc["IpcMode"]!="private" or hc.get("Devices")
        or hc.get("DeviceRequests") or hc.get("Binds") or hc.get("VolumesFrom")):
        raise ValueError("inspect_controls")
    binds=[m for m in info["Mounts"] if m["Type"]!="tmpfs"]
    if (len(binds)!=1 or binds[0]["Type"]!="bind" or binds[0]["Destination"]!="/repo"
        or binds[0]["RW"] or Path(binds[0]["Source"]).resolve()!=repo):
        raise ValueError("bind_scope")
    pid=state["Pid"]
    status=dict(s.split(":",1) for s in read(f"/proc/{pid}/status").splitlines() if ":" in s)
    if status["NoNewPrivs"].strip()!="1" or int(status["CapEff"],16) or status["Uid"].split()[1]=="0":
        raise ValueError("worker_privileges")
    if os.readlink(f"/proc/{pid}/ns/time")!=os.readlink("/proc/self/ns/time"):
        raise ValueError("clock_namespace")
    cg=Path(identity["cgroup"])
    identity["stage"]="host_mountinfo_and_capacity"
    capacities=mounts(pid)
    identity["stage"]="host_cgroup_sample"
    return cg,{"mountCapacities":capacities,"lastLiveSample":sample(cg)}


def cleanup(name,cid,cg,deadline):
    # Never kill a name collision or a container not created by this job.
    if cid is None:
        rows=docker(["container","ls","-a","--no-trunc","--filter",
                     "label=atlas.regional.job="+name,"--format","{{.ID}} {{.Names}}"],deadline)
        candidates=[row.split()[0] for row in rows.decode("ascii").splitlines()
                    if row.split()[-1:]==[name]]
        if len(candidates)>1:
            raise ValueError("cleanup_identity_ambiguous")
        cid=candidates[0] if candidates else None
    actions=(["container","kill",cid],["container","rm","--force",cid]) if cid else ()
    for action in actions:
        try:
            docker(action,deadline)
        except (ValueError,TimeoutError):
            pass
    listing=docker(["container","ls","-a","--no-trunc","--format","{{.ID}} {{.Names}}"],deadline)
    if any(cid and row.split()[:1]==[cid] for row in listing.decode("ascii").splitlines()):
        raise ValueError("container_cleanup_unproved")
    exists=cg is not None and cg.exists()
    if exists and "populated 0" not in read(cg/"cgroup.events").splitlines():
        raise ValueError("descendant_cleanup_unproved")
    # Absence of the Docker object is not proof of image/build-cache cleanup.
    # If the cgroup identity was never established, say so.
    return {"ownedContainerAbsent":True,"cgroupIdentified":cg is not None,
            "identifiedCgroupAbsent":cg is not None and not exists,
            "identifiedCgroupUnpopulated":bool(exists)}


def worker_arguments(repo, reviewed_sha, image, job_start, name):
    return ["container","create","--name",name,"--label","atlas.regional.job="+name,
            "--pull=never","--interactive",
            "--user","65532:65532","--read-only","--cap-drop=ALL","--security-opt","no-new-privileges",
            "--memory",str(MEMORY),"--memory-swap",str(MEMORY),"--pids-limit",str(PIDS),
            "--shm-size",str(SHM),"--ipc","private","--restart=no","--log-driver=none",
            "--network","bridge","--mount",f"type=bind,source={repo},target=/repo,readonly",
            "--tmpfs",f"/scratch:rw,noexec,nosuid,nodev,size={SCRATCH},uid=65532,gid=65532,mode=0700",
            "--env","TMPDIR=/scratch",*sum((["--env",k+"="] for k in
             ("HTTP_PROXY","HTTPS_PROXY","ALL_PROXY","NO_PROXY","http_proxy","https_proxy","all_proxy","no_proxy")),[]),
            image,"/opt/atlas/bin/python","/repo/tools/regional_real_worker.py",
            "--job-start",str(job_start),"--scratch","/scratch","--commit",reviewed_sha,
            "--memory-ceiling",str(MEMORY),"--scratch-ceiling",str(SCRATCH),"--pids-ceiling",str(PIDS)]


def run_worker(repo, reviewed_sha, image, job_start, name):
    """Draft worker phase only, after outer setup/approval; not standalone."""
    repo=Path(repo).resolve(strict=True)
    if ("," in str(repo) or not re.fullmatch(r"[0-9a-f]{40}",reviewed_sha)
        or not re.fullmatch(r"sha256:[0-9a-f]{64}",image)
        or not re.fullmatch(r"atlas-regional-[0-9a-f]{32}",name)
        or not 0<=time.monotonic()-job_start<SETUP):
        raise ValueError("launcher_inputs")
    setup_end=job_start+SETUP
    cleanup_end=setup_end+WORK+CLEANUP
    if cmd(["git","-C",str(repo),"rev-parse","HEAD"],setup_end).decode().strip()!=reviewed_sha:
        raise ValueError("candidate_sha")
    if cmd(["git","-C",str(repo),"status","--porcelain","--untracked-files=all"],setup_end):
        raise ValueError("candidate_dirty")
    floors(repo)
    # The outer watchdog must choose and retain this unique name beforehand.
    cg=cid=p=None
    identity={"containerName":name,"stage":"create"}
    host={}
    final_state=None
    data=bytearray()
    result=None
    stage="create"
    try:
        created=docker(worker_arguments(repo,reviewed_sha,image,job_start,name),setup_end).decode().strip()
        if not re.fullmatch(r"[0-9a-f]{64}",created):
            raise ValueError("container_id")
        cid=created
        identity["containerId"]=cid
        stage="containment"
        p=subprocess.Popen(["docker","container","start","-ai",cid],stdin=subprocess.PIPE,
                           stdout=subprocess.PIPE,stderr=subprocess.STDOUT)
        with selectors.DefaultSelector() as sel:
            sel.register(p.stdout,selectors.EVENT_READ)
            while b"\n" not in data:
                if not sel.select(left(setup_end)):
                    raise TimeoutError("preflight_timeout")
                chunk=os.read(p.stdout.fileno(),4096)
                if not chunk or len(data)+len(chunk)>CAP:
                    raise ValueError("preflight_output")
                data.extend(chunk)
            first,_,tail=bytes(data).partition(b"\n")
            obs=json.loads(first)
            if (tail or obs.get("schema")!="regional-containment-observation-v1"
                or obs.get("status")!="observations-only" or obs.get("blockers")
                or obs.get("transferAuthorized") is not False):
                raise ValueError("worker_observation")
            identity["stage"]="host_identity_and_controls"
            cg,host=verify(cid,image,repo,name,identity,setup_end)
            host["floors"]=floors(repo)
            left(setup_end)
            stage="work"
            work_end=min(setup_end+WORK,time.monotonic()+WORK)
            p.stdin.write(("REVIEWED_HOST_RELEASE "+reviewed_sha+"\n").encode("ascii"))
            p.stdin.flush()
            p.stdin.close()
            while True:
                left(work_end)
                host["floors"]=floors(repo)
                if cg.exists():
                    host["lastLiveSample"]=sample(cg)
                if not sel.select(min(0.5,left(work_end))):
                    if p.poll() is not None:
                        raise ValueError("worker_missing_evidence")
                    continue
                chunk=os.read(p.stdout.fileno(),4096)
                if not chunk:
                    break
                data.extend(chunk)
                if len(data)>CAP:
                    raise ValueError("worker_output_cap")
            client_exit=p.wait(timeout=left(work_end))
            lines=bytes(data).splitlines()
            if len(lines)!=2:
                raise ValueError("worker_report_count")
            final=json.loads(lines[1])
            if not isinstance(final,dict):
                raise ValueError("worker_report_format")
            state=inspect_state(cid,work_end)["State"]
            final_state={key:state[key] for key in ("Running","ExitCode","OOMKilled","Dead")}
            if final.get("status")=="incomplete":
                result={"status":"incomplete","stage":"worker_report","worker":final}
            elif (client_exit or final_state["Running"] or final_state["Dead"]
                  or final_state["ExitCode"]!=0 or final_state["OOMKilled"]):
                raise ValueError("worker_exit_or_oom")
            elif final.get("candidateCommit")!=reviewed_sha or final.get("metadataRevalidated") is not True:
                raise ValueError("worker_report_identity")
            else:
                result={"status":"worker_finished_pending_outer_cleanup","worker":final}
    except Exception as exc:
        result={"status":"incomplete","stage":stage,**failure(exc)}
    finally:
        # Preserve identity on a failed mount/namespace/control check as well
        # as a failed observation. Never infer final peak from a live sample.
        if cg is None and identity.get("cgroup"):
            cg=Path(identity["cgroup"])
        if cid and final_state is None:
            try:
                info=inspect_state(cid,cleanup_end)
                state=info["State"]
                final_state={key:state[key] for key in ("Running","ExitCode","OOMKilled","Dead")}
                if state["Running"] and cg is None:
                    remember_identity(info,cid,identity)
                    cg=Path(identity["cgroup"])
            except Exception as exc:
                host["finalInspectionFailure"]=failure(exc)
        if cg is not None and cg.exists():
            try:
                host["lastPreCleanupSample"]=sample(cg)
            except Exception as exc:
                host["finalSampleFailure"]=failure(exc)
                result["status"]="incomplete"
        try:
            evidence=cleanup(name,cid,cg,cleanup_end)
        except Exception as exc:
            evidence={"status":"unproved",**failure(exc)}
            result["status"]="incomplete"
        finally:
            if p is not None:
                try:
                    if p.poll() is None:
                        p.kill()
                        p.wait(timeout=2)
                    if not p.stdin.closed:
                        p.stdin.close()
                    p.stdout.close()
                except Exception as exc:
                    host["clientCleanupFailure"]=failure(exc)
                    result["status"]="incomplete"
    result["host"]=host
    result["identity"]=identity
    result["dockerStateBeforeCleanup"]=final_state
    result["workerCleanup"]=evidence
    if not evidence.get("ownedContainerAbsent") or not evidence.get("cgroupIdentified"):
        result["status"]="incomplete"
    result["qualifiedCases"]=0
    result["automaticRoutingCredit"]=0
    return result
