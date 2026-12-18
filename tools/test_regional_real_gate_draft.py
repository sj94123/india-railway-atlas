import hashlib
import io
import unittest
from regional_real_gate_draft import Budget, Pin, ScanCounts, SOURCE, MAX_BYTES, GIB, preflight, verify_local


class GateTests(unittest.TestCase):
    def pin(self, b):
        return Pin(SOURCE, len(b), hashlib.md5(b).hexdigest())

    def test_pin(self):
        for name, length, digest in [('latest', 1, 'a'*32), (SOURCE, 0, 'a'*32), (SOURCE, MAX_BYTES+1, 'a'*32), (SOURCE, True, 'a'*32), (SOURCE, 1, 'x'*32)]:
            with self.assertRaises(ValueError):
                Pin(name, length, digest)

    def test_local(self):
        b = b'local synthetic bytes'
        self.assertEqual(verify_local(io.BytesIO(b), self.pin(b), lambda: None)['sha256'], hashlib.sha256(b).hexdigest())
        for bad in (b[:-1], b+b'x', b'x'*len(b)):
            with self.assertRaises(ValueError):
                verify_local(io.BytesIO(bad), self.pin(b), lambda: None)

    def test_resource(self):
        preflight(8*GIB, 6*GIB)
        for disk, ram in [(8*GIB-1, 6*GIB), (8*GIB, 6*GIB-1)]:
            with self.assertRaises(ValueError):
                preflight(disk, ram)

    def test_deadline(self):
        now = [0]
        budget = Budget(0, lambda: now[0])
        self.assertEqual(budget.begin('setup'), 60)
        now[0] = 20
        budget.finish()
        self.assertEqual(budget.begin('transfer'), 860)
        now[0] = 860
        with self.assertRaises(TimeoutError):
            budget.finish()

    def test_counts(self):
        counts = ScanCounts()
        def interrupted(mode, wanted):
            yield 1
            raise RuntimeError('incomplete')
        with self.assertRaises(RuntimeError):
            list(counts.wrap('raw', interrupted)('ids', None))
        self.assertEqual(counts.started['raw:ids'], 1)
        self.assertEqual(counts.completed['raw:ids'], 0)
        self.assertEqual(list(counts.wrap('filtered', lambda m,w: iter([1,2]))('inventory', None)), [1,2])
        self.assertEqual(counts.completed['filtered:inventory'], 1)
