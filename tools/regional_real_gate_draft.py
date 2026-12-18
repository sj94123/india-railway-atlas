"""Offline policy primitives only; no acquisition, runner or routing authorization."""
import hashlib
import re
import time
from collections import Counter
from dataclasses import dataclass

MIB = 1024**2
GIB = 1024**3
SOURCE = 'central-zone-261215.osm.pbf'
CASES = ('INDB', 'DWX', 'KMJ', 'MRDD', 'GPC')
MAX_BYTES = 400 * MIB
TOTAL = 25 * 60
RESERVE = 60
CAPS = {'setup': 60, 'transfer': 840, 'verify': 60, 'filter_scan': 480}


@dataclass(frozen=True)
class Pin:
    name: str
    length: int
    md5: str

    def __post_init__(self):
        if self.name != SOURCE:
            raise ValueError('source_name')
        if type(self.length) is not int or not 0 < self.length <= MAX_BYTES:
            raise ValueError('source_length')
        if not isinstance(self.md5, str) or not re.fullmatch('[0-9a-f]{32}', self.md5):
            raise ValueError('source_md5')


class Budget:
    def __init__(self, started, clock=time.monotonic):
        self.clock = clock
        self.deadline = started + TOTAL
        self.finished = {}
        self.active = None

    def begin(self, phase):
        order = tuple(CAPS)
        if self.active is not None or len(self.finished) >= len(order) or phase != order[len(self.finished)]:
            raise ValueError('phase_order')
        now = self.clock()
        # Do not spend the downstream allowance or cleanup reserve on transfer.
        later = sum(CAPS[p] for p in order[order.index(phase)+1:])
        until = min(now + CAPS[phase], self.deadline - RESERVE - later)
        if until <= now:
            raise TimeoutError('phase_budget')
        self.active = (phase, now, until)
        return until

    def check(self):
        if self.active is None or self.clock() >= self.active[2]:
            raise TimeoutError('phase_budget')

    def finish(self):
        self.check()
        phase, start, _ = self.active
        self.finished[phase] = round(self.clock() - start, 3)
        self.active = None


def preflight(free_disk, available_ram):
    if free_disk < 8 * GIB:
        raise ValueError('disk_preflight')
    if available_ram < 6 * GIB:
        raise ValueError('ram_preflight')


def verify_local(stream, pin, check):
    """Read a local binary stream only; no path or network creation here."""
    md5 = hashlib.md5(usedforsecurity=False)
    sha = hashlib.sha256()
    size = 0
    while True:
        check()
        # At most one extra byte is examined to detect a length mismatch.
        chunk = stream.read(min(MIB, pin.length - size + 1))
        if not chunk:
            break
        size += len(chunk)
        if size > pin.length:
            raise ValueError('length_mismatch')
        md5.update(chunk)
        sha.update(chunk)
    check()
    if size != pin.length or md5.hexdigest() != pin.md5:
        raise ValueError('pin_mismatch')
    return {'bytes': size, 'md5': md5.hexdigest(), 'sha256': sha.hexdigest()}


class ScanCounts:
    """Count completed logical passes, not bytes or underlying physical reads."""
    def __init__(self):
        self.started = Counter()
        self.completed = Counter()

    def wrap(self, label, reader):
        if label not in ('raw', 'filtered'):
            raise ValueError('scan_label')
        def read(mode, wanted):
            if mode not in ('inventory', 'ways', 'ids'):
                raise ValueError('scan_mode')
            key = label + ':' + mode
            self.started[key] += 1
            yield from reader(mode, wanted)
            self.completed[key] += 1
        return read
