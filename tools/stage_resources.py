"""Fail-closed limits for the free public-runner staging workflow."""
import argparse
import os
import pathlib
import shutil
import stat

GIB = 1024**3
BUNDLE_CAP = 200 * 1024**2


def require(condition, message):
    if not condition:
        raise ValueError(message)


def confirmed(value):
    require(value == "true", "existing free artifact/Packages headroom not confirmed")


def authorize_validation(env):
    mode = env.get("STAGE_HANDOFF_MODE", "artifact")
    if mode == "artifact":
        confirmed(env.get("FREE_STORAGE_CONFIRMED"))
    elif mode == "ephemeral":
        require(env.get("FREE_STORAGE_CONFIRMED") == "false" and
                env.get("EPHEMERAL_REVIEW_CONFIRMED") == "true",
                "separate log-only review not confirmed")
    else:
        raise ValueError("unknown handoff mode")


def effective_memory(mem_available, membership, root):
    """Account for remaining memory under visible cgroup ancestors."""
    root = pathlib.Path(root)
    limits = [mem_available]
    for line in membership.splitlines():
        _, controllers, relative = line.split(":", 2)
        if controllers == "":
            base, limit_name, usage_name = root, "memory.max", "memory.current"
        elif "memory" in controllers.split(","):
            base, limit_name, usage_name = root / "memory", "memory.limit_in_bytes", "memory.usage_in_bytes"
        else:
            continue
        path = base / relative.lstrip("/")
        require(path.is_relative_to(base) and ".." not in path.parts, "invalid cgroup path")
        require(path.is_dir(), "memory cgroup path not visible")
        for current in (path, *path.parents):
            if not current.is_relative_to(base):
                break
            limit_file = current / limit_name
            if limit_file.exists():
                raw = limit_file.read_text().strip()
                if raw != "max":
                    limit = int(raw)
                    used = int((current / usage_name).read_text().strip())
                    limits.append(max(0, limit - used))
    return min(limits)


def check_resources(disk_free, memory_available):
    require(disk_free >= 8 * GIB, "less than 8 GiB free disk")
    require(memory_available >= 12 * GIB, "less than 12 GiB effective available RAM")


def preflight(path):
    mem = pathlib.Path("/proc/meminfo").read_text()
    fields = [line.split() for line in mem.splitlines() if line.startswith("MemAvailable:")]
    require(len(fields) == 1 and fields[0][2] == "kB", "MemAvailable missing")
    memory = effective_memory(int(fields[0][1]) * 1024,
                              pathlib.Path("/proc/self/cgroup").read_text(), "/sys/fs/cgroup")
    disk = shutil.disk_usage(path).free
    print(f"free disk={disk} bytes, effective available RAM={memory} bytes", flush=True)
    check_resources(disk, memory)


def bundle_bytes(root, cap=BUNDLE_CAP):
    require(root.is_dir() and not root.is_symlink(), "bundle directory required")
    total = count = 0
    for path in root.rglob("*"):
        mode = path.lstat().st_mode
        require(not any(part.startswith(".") for part in path.relative_to(root).parts),
                "hidden bundle member")
        if stat.S_ISDIR(mode):
            continue
        require(stat.S_ISREG(mode), "nonregular bundle member")
        total += path.stat().st_size
        count += 1
        require(total <= cap, "bundle exceeds 200 MiB cap")
    require(count > 0 and (root / "candidate-binding.json").is_file(), "empty or unbound bundle")
    print(f"bundle: {count} regular files, {total} bytes", flush=True)
    return total


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["preflight", "bundle"])
    parser.add_argument("path", type=pathlib.Path)
    args = parser.parse_args()
    authorize_validation(os.environ)
    if args.mode == "preflight":
        preflight(args.path)
    else:
        bundle_bytes(args.path)


if __name__ == "__main__":
    main()
