import hashlib
import io
import os
import subprocess
import sys
import time
import unittest
from types import SimpleNamespace
from regional_real_supervisor import binding, copy_exact, resource_sample, supervise, SOURCE_URL, linux_sample

class SupervisorTests(unittest.TestCase):
    def pin(self, data):
        return SimpleNamespace(name=SOURCE_URL.rsplit('/', 1)[1], length=len(data), md5=hashlib.md5(data).hexdigest())

    def test_invalid_resource(self):
        for x in (float('nan'), float('inf'), True, None, -1):
            with self.assertRaises(ValueError):
                resource_sample(x, 10, 1, disk_floor=2, ram_floor=2, rss_limit=3)
        with self.assertRaises(RuntimeError):
            resource_sample(10, 10, 4, disk_floor=2, ram_floor=2, rss_limit=3)

    def test_binding(self):
        p = self.pin(b'abc')
        self.assertEqual(binding(p, SOURCE_URL, 'a'*40, 'b'*64)['bytes'], 3)
        with self.assertRaises(ValueError):
            binding(p, SOURCE_URL+'?x', 'a'*40, 'b'*64)

    def test_copy(self):
        p = self.pin(b'abc')
        out = io.BytesIO()
        self.assertEqual(copy_exact(io.BytesIO(b'abc'), out, p, lambda: None)['bytes'], 3)
        for data in (b'ab', b'abcd', b'xyz'):
            out = io.BytesIO()
            with self.assertRaises(ValueError):
                copy_exact(io.BytesIO(data), out, p, lambda: None)
            self.assertLessEqual(len(out.getvalue()), 3)

    def run_child(self, code, sampler, seconds=0.3):
        now = time.monotonic()
        return supervise([sys.executable, '-c', code], now+seconds, now+seconds+1,
                         sampler, cwd=os.getcwd(), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         disk_floor=2, ram_floor=2, rss_limit=3)

    def sample(self, pid):
        return resource_sample(10, 10, 1, disk_floor=2, ram_floor=2, rss_limit=3)

    def test_success_and_timeout(self):
        self.assertEqual(self.run_child('pass', self.sample, 3)['status'], 'complete')
        result = self.run_child('import time; time.sleep(10)', self.sample)
        self.assertEqual(result['reason'], 'deadline')
        self.assertTrue(result['group_gone'])
        self.assertEqual(result['status'], 'incomplete')

    def test_resource_abort(self):
        def sampler(pid):
            return dict(free_disk=10, available_ram=10, group_rss=4 if pid else 1)
        result = self.run_child('import time; time.sleep(10)', sampler)
        self.assertEqual(result['status'], 'incomplete')
        self.assertTrue(result['group_gone'])
        self.assertIn('RuntimeError', result['reason'])
        self.assertEqual(result['peak_sampled_rss'], 4)

    def test_linux_sample(self):
        v = linux_sample(os.getcwd(), os.getpgrp())
        self.assertGreater(v['group_rss'], 0)
        self.assertGreater(v['available_ram'], 0)

if __name__ == '__main__':
    unittest.main()
