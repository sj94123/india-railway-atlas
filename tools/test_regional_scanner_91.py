import time
import unittest
import regional_scanner_91 as m


def row(kind, ident, tags=None, refs=()):
    return {"key": (kind, ident), "tags": tags or {}, "refs": list(refs), "version": 1}


def reader(rows):
    def read(mode, wanted):
        return (r for r in rows if mode == "inventory" or
                (mode == "ids" and r["key"] in wanted) or
                (mode == "ways" and r["key"][0] == "w"))
    return read


class ScannerTests(unittest.TestCase):
    def test_direct_and_excluded_and_code_only(self):
        seed = m.CASES["DWX"]
        a = row("n", seed, {"railway": "station", "railway:ref": "DWX"})
        b = row("n", 3, {"railway": "stop", "railway:ref": "DWX"})
        c = row("n", 4)
        direct = row("w", 5, {"railway": "rail"}, [("n", seed), ("n", 4), ("n", seed)])
        road = row("w", 6, {"highway": "service"}, [("n", seed), ("n", 4)])
        code = row("w", 7, {"railway": "rail"}, [("n", 3), ("n", 4)])
        raw = [a, b, c, direct, road, code]
        filtered = [a, b, c, direct, code]
        out = m.report(reader(raw), reader(filtered), time.monotonic() + 5)
        d = out["cases"]["DWX"]
        self.assertEqual(d["rawDirectOccurrences"], 3)
        self.assertEqual(d["rawCodeOnlyOccurrences"], 1)
        self.assertEqual(d["filteredOccurrences"], 3)
        self.assertEqual(d["rawMissingDependencies"], 0)
        self.assertEqual(out["qualifiedCases"], 0)
        self.assertEqual(len(out["outsideNotTested"]), 9)
        with self.assertRaisesRegex(ValueError, "acquisition_way_lost"):
            m.report(reader(raw), reader([a,b,c,code]), time.monotonic()+5)

    def test_explicit_roles_and_clipped_members(self):
        seed = m.CASES["INDB"]
        a = row("n", seed, {"railway":"station", "railway:ref":"INDM"})
        b = row("n", 8, {"railway":"stop"})
        w = row("w", 9, {"railway":"rail"}, [("n",8),("n",10)])
        r = row("r", 9, {"public_transport":"stop_area"}, [("n",seed,"station"),("n",8,"stop"),("w",11,"platform")])
        rows = [a,b,w,r]
        d = m.report(reader(rows), reader(rows), time.monotonic()+5)["cases"]["INDB"]
        self.assertFalse(d["seedExactCode"])
        self.assertEqual(d["rawExplicitRoleOccurrences"],1)
        self.assertEqual(d["rawMissingDependencies"],2)
        self.assertEqual(d["rawParentAreas"],[('r',9)])
        self.assertEqual(d["status"],"unknown-not-routing-evidence")

    def test_time_and_duplicate_fail_closed(self):
        with self.assertRaisesRegex(ValueError,"scan_budget"):
            m.report(reader([]),reader([]),time.monotonic()-1)
        a = row("n",m.CASES["DWX"])
        with self.assertRaisesRegex(ValueError,"duplicate_typed_id"):
            m.report(reader([a,a]),reader([]),time.monotonic()+5)


if __name__ == "__main__":
    unittest.main()
