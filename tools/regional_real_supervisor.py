"""Offline draft: bounded local streams and Linux process-group supervision.
No network transport, workflow entrypoint or permission to run real data.
"""
import hashlib
import math
import os
import re
import signal
import shutil
import subprocess
import time

GIB = 1024**3
MAX_BYTES = 400 * 1024**2
SOURCE_URL = 'https://download.geofabrik.de/asia/india/central-zone/central-zone-261215.osm.pbf'


def finite(value, minimum=0):
    if type(value) not in (int, float) or not math.isfinite(value) or value < minimum:
        raise ValueError('invalid_measurement')
    return value


def resource_sample(disk, ram, rss, *, disk_floor, ram_floor, rss_limit):
    values = [finite(x) for x in (disk, ram, rss, disk_floor, ram_floor, rss_limit)]
    d, m, r, df, mf, rl = values
    if d < df or m < mf or r > rl:
        raise RuntimeError('resource_limit')
    return {'free_disk': d, 'available_ram': m, 'group_rss': r}


def validate_pin(pin):
    if pin.name != SOURCE_URL.rsplit('/', 1)[1] or type(pin.length) is not int or not 0 < pin.length <= MAX_BYTES:
        raise ValueError('source_pin')
    if not isinstance(pin.md5, str) or not re.fullmatch('[0-9a-f]{32}', pin.md5):
        raise ValueError('source_digest')


def binding(pin, url, commit, policy):
    validate_pin(pin)
    if url != SOURCE_URL or pin.name != url.rsplit('/', 1)[1]:
        raise ValueError('canonical_source')
    if not re.fullmatch('[0-9a-f]{40}', commit) or not re.fullmatch('[0-9a-f]{64}', policy):
        raise ValueError('revision_binding')
    return dict(url=url, source=pin.name, bytes=pin.length, md5=pin.md5,
                commit=commit, policy_sha256=policy)


def copy_exact(source, destination, pin, check):
    """Local stream primitive; caller must own an exclusive scratch destination.
    Never write an excess byte; caller must discard partial output on failure.
    Blocked reads require the external supervisor.
    """
    validate_pin(pin)
    remaining = pin.length
    md5 = hashlib.md5(usedforsecurity=False)
    sha = hashlib.sha256()
    while remaining:
        check()
        requested = min(1024**2, remaining)
        block = source.read(requested)
        if not block or len(block) > requested:
            raise ValueError('stream_length')
        if destination.write(block) != len(block):
            raise OSError('short_write')
        md5.update(block)
        sha.update(block)
        remaining -= len(block)
    check()
    if source.read(1) or md5.hexdigest() != pin.md5:
        raise ValueError('stream_pin')
    check()
    return {'bytes': pin.length, 'md5': pin.md5, 'sha256': sha.hexdigest()}


def linux_sample(cwd, pgid):
    """Linux runner sample, not a kernel quota. RSS may double-count shared pages.
    Ignore processes that exit during enumeration; reject other read errors.
    """
    ram = None
    with open('/proc/meminfo', encoding='ascii') as f:
        for line in f:
            fields = line.split()
            if fields and fields[0] == 'MemAvailable:':
                if len(fields) != 3 or fields[2] != 'kB':
                    raise ValueError('meminfo_units')
                ram = int(fields[1]) * 1024
                break
    rss = 0
    if pgid is not None:
        with os.scandir('/proc') as entries:
            for entry in entries:
                if not entry.name.isdecimal():
                    continue
                try:
                    with open(entry.path + '/stat', encoding='utf-8', errors='replace') as f:
                        fields = f.read().rsplit(')', 1)[1].split()
                    # stat fields after comm start at field 3 (state).
                    if int(fields[2]) == pgid:
                        rss += max(0, int(fields[21])) * os.sysconf('SC_PAGE_SIZE')
                except (FileNotFoundError, ProcessLookupError):
                    continue
    return {'free_disk': shutil.disk_usage(cwd).free,
            'available_ram': finite(ram), 'group_rss': rss}


def supervise(argv, deadline, cleanup_deadline, sample, *, cwd, stdout, stderr,
              disk_floor, ram_floor, rss_limit):
    """Absolute monotonic deadlines; no shell; monitor ordinary process-group children.
    Sampling is not a kernel aggregate quota; detached descendants are unsupported.
    Caller supplies a nonblocking trusted resource sampler and bounded log sinks.
    """
    finite(deadline)
    for limit in (disk_floor, ram_floor, rss_limit):
        finite(limit, 1)
    finite(cleanup_deadline)
    if not time.monotonic() < deadline < cleanup_deadline:
        raise TimeoutError('invalid_deadlines')
    evidence = {'status': 'incomplete', 'reason': 'not_started', 'samples': 0,
                'peak_sampled_rss': 0, 'min_sampled_disk': None,
                'min_sampled_ram': None, 'group_gone': False}
    proc = None
    def measure(pid):
        v = sample(pid)
        rss, disk, ram = (finite(v[k]) for k in ('group_rss', 'free_disk', 'available_ram'))
        evidence['samples'] += 1
        evidence['peak_sampled_rss'] = max(evidence['peak_sampled_rss'], rss)
        for k, val in [('min_sampled_disk', disk), ('min_sampled_ram', ram)]:
            old = evidence[k]
            evidence[k] = val if old is None else min(old, val)
        resource_sample(disk, ram, rss, disk_floor=disk_floor,
                        ram_floor=ram_floor, rss_limit=rss_limit)
    def alive():
        try:
            os.killpg(proc.pid, 0)
            return True
        except ProcessLookupError:
            return False
    try:
        measure(None)
        if time.monotonic() >= deadline:
            raise TimeoutError('deadline')
        proc = subprocess.Popen(argv, cwd=cwd, stdout=stdout, stderr=stderr,
                                stdin=subprocess.DEVNULL, start_new_session=True)
        while True:
            if time.monotonic() >= deadline:
                evidence['reason'] = 'deadline'
                break
            code = proc.poll()
            measure(proc.pid if code is None or alive() else None)
            if time.monotonic() >= deadline:
                evidence['reason'] = 'deadline'
                break
            if code is not None:
                evidence['returncode'] = code
                evidence['reason'] = 'exit_nonzero' if code else ('descendants_alive' if alive() else 'ok')
                break
            time.sleep(min(0.05, max(0, deadline-time.monotonic())))
    except (OSError, ValueError, RuntimeError, KeyError, TypeError, IndexError) as exc:
        evidence['reason'] = 'monitor_or_launch_failure:' + type(exc).__name__
    finally:
        if proc is not None:
            if alive():
                try:
                    os.killpg(proc.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
            while time.monotonic() < cleanup_deadline:
                proc.poll()
                if not alive():
                    evidence['group_gone'] = True
                    break
                time.sleep(min(0.05, max(0, cleanup_deadline-time.monotonic())))
        else:
            evidence['group_gone'] = True
    if evidence['reason'] == 'ok' and evidence['group_gone']:
        evidence['status'] = 'complete'
    return evidence
