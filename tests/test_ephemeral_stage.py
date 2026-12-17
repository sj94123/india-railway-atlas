import hashlib
import json
import pathlib
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from stage_resources import authorize_validation
from ephemeral_stage_report import emit, prepare, reconstruct, diagnostic, canonical, sha, NAMES, LIMIT, SUMMARY

ENV = {"STAGE_HANDOFF_MODE": "ephemeral", "FREE_STORAGE_CONFIRMED": "false",
       "EPHEMERAL_REVIEW_CONFIRMED": "true", "GITHUB_SHA": "a"*40,
       "GITHUB_RUN_ID": "123", "GITHUB_RUN_ATTEMPT": "1"}


def source_fixture(env):
    return {"schemaVersion":1, "status":"source-validated-not-accepted",
            "candidateCommit":env["GITHUB_SHA"], "bindingSha256":"b"*64, "fixture":True,
            "metrics":{"stations":3,"runs":2,"nodes":4,"edges":3,"cells":1,
                       "sourceWaysWithRuns":2,"unresolvedStationAreas":[],
                       "externalSourceWays":{"includedWays":2,"includedCategories":{"operational":2},
                                             "excludedCategories":{},"excludedWayIds":{}}}}


def make_reports(root, env, source=None, route_padding="ok", verbose_success=False,
                 reason_count=0):
    # Real oracle pair count and substantial synthetic raw tags, not real observations.
    source = source if source is not None else source_fixture(env)
    identity = {k:source[k] for k in ("candidateCommit","bindingSha256")}
    oracle = json.loads((ROOT/"tests/nationwide_replay_oracle.json").read_text())
    tags = {"railway":"rail","gauge":"1676","name":"synthetic "+ "x"*512,
            "operator":"synthetic"}
    way = {"id":10,"run":0,"tags":tags,"geometrySha256":"d"*64}
    success = {"status":"ok","km":1.2,"loaded":2,"attachments":[],
               "unknownGauge":False,"unknownNetwork":False,"pointCount":3,"waySteps":3,
               "waySequenceSha256":"e"*64,"geometrySha256":"f"*64,"waySamples":[way]*3}
    route = {**identity,"status":"review-required-not-accepted","stationDenominator":3,
             "coverage":{"resolved":2,"unresolved":1,"noClaim":0,"networkBlocked":0},
             "reasons":{"synthetic":3},"pairs":[
                 {"a":p[0],"b":p[1],"stationIds":["1","3"],"historicalKm":p[4],
                  "historicalTileBudget":p[5],"automatic":[success,success],
                  "historicalEdgeSelection":"no-exact-eligible-historical-edge-or-selection-not-needed"}
                 for p in oracle["pairs"]],
             "sectionSamples":[{"pair":[p[0],p[1]],"wayId":10,"run":0,
                                "status":"ok","km":1.2,"loaded":2,
                                "individualSegmentFallback":False} for p in oracle["pairs"]],
             "trackSamples":[{"id":i,"tile":"22_77","status":"source-row-present",
                              "rows":[{"tags":tags,"lifecycle":"operational",
                                       "firstVertices":[{"lat":22,"lon":77}],
                                       "geometrySha256":"d"*64}]} for i in range(16)],
             "minimumThresholds":{"eligible":3,"coverageMet":True,"directionalMet":False,
                                  "groups":{"westCentral":False,"Delhi":False,"eastNortheast":False}},
             "syntheticPadding":route_padding}
    if verbose_success:
        # Shape only: 24 automatic and 18 historical selected successes, not
        # evidence of national acceptance. Use distinct ordered pair rows.
        for i, pair in enumerate(route["pairs"]):
            if i < 9:
                pair["historicalEdgeSelection"] = [success, success]
        route["automaticDirectionalSuccesses"] = 24
        route["historicalSelectedDirectionalSuccesses"] = 18
        route["sourceAvailabilitySample"] = {
            "selection": "synthetic census shape, not an estimate",
            "counts": {"none": 60, "unavailable": 4},
            "rows": [{"id": str(i), "type": "node", "scope": "national",
                      "evidence": "none" if i < 60 else "unavailable",
                      "gaugeTagPresent": False} for i in range(64)]}
    if reason_count:
        route["reasons"].update({f"synthetic-reason-{i:04d}-" + "x"*32: 1
                                 for i in range(reason_count)})
    raw_route = json.dumps(route, indent=2).encode()
    browser = {**identity,"status":"review-required-not-accepted",
               "machineReportSha256":sha(raw_route),"cases":[
                   {"kind":kind,"mode":mode,"status":"observed-pass" if kind=="positive" else "missing-sample"}
                   for mode in ("Chromium desktop","Chromium simulated touch")
                   for kind in ("positive","unresolved")]}
    raw_reports = {NAMES[1]:json.dumps(source, indent=2).encode(),NAMES[2]:raw_route,
                   NAMES[3]:json.dumps(browser, indent=2).encode()}
    index = {**identity,"status":"review-required-not-accepted","schemaVersion":1,
             "runId":int(env["GITHUB_RUN_ID"]),"runAttempt":int(env["GITHUB_RUN_ATTEMPT"]),
             "files":{name:{"bytes":len(raw),"sha256":sha(raw)} for name,raw in raw_reports.items()}}
    for name,raw in raw_reports.items():
        (root/name).write_bytes(raw)
    (root/NAMES[0]).write_text(json.dumps(index))


class EphemeralStage(unittest.TestCase):
    def test_separate_gate(self):
        authorize_validation(ENV)
        authorize_validation({"FREE_STORAGE_CONFIRMED": "true"})
        for changes in ({"FREE_STORAGE_CONFIRMED": "true"},
                        {"EPHEMERAL_REVIEW_CONFIRMED": "false"},
                        {"STAGE_HANDOFF_MODE": "unknown"}):
            with self.assertRaises(ValueError):
                authorize_validation({**ENV, **changes})
        with self.assertRaises(ValueError):
            authorize_validation({"FREE_STORAGE_CONFIRMED": "false"})

    def fixture(self, root, payload="ok", source=None):
        make_reports(root, ENV, source=source, route_padding=payload)

    def test_log_binding_and_chunks(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            self.fixture(root, "x"*5000)
            lines = []
            emit(root, ENV, lines.append)
            for name, (_, _, compact) in prepare(root, ENV).items():
                prefix = f"EVIDENCE_CHUNK {name} "
                chunks = [line.split(" ", 3)[3] for line in lines if line.startswith(prefix)]
                self.assertEqual("".join(chunks).encode(), compact)
            with self.assertRaises(ValueError):
                prepare(root, {**ENV, "GITHUB_RUN_ATTEMPT": "2"})
            parsed = reconstruct(lines, ENV["GITHUB_SHA"], 123, 1)
            self.assertEqual(parsed[NAMES[3]]["machineReportSha256"],
                             sha((root/NAMES[2]).read_bytes()))
            self.assertEqual(reconstruct(("2026-12-17T10:00:00.000Z "+x for x in lines),
                                         ENV["GITHUB_SHA"], 123, 1), parsed)
            for i in [next(i for i,x in enumerate(lines) if x.startswith("EVIDENCE_CHUNK ")),
                      next(i for i,x in enumerate(lines) if x.startswith("EVIDENCE "))]:
                for bad in (lines[:i]+lines[i+1:], lines[:i]+[lines[i]]+lines[i:]):
                    with self.assertRaises(ValueError):
                        reconstruct(bad, ENV["GITHUB_SHA"], 123, 1)
            i = next(i for i,x in enumerate(lines) if x.startswith("EVIDENCE_CHUNK "))
            bad = list(lines)
            bad[i] = bad[i][:-1] + ("X" if bad[i][-1] != "X" else "Y")
            with self.assertRaises(ValueError):
                reconstruct(bad, ENV["GITHUB_SHA"], 123, 1)
            for rev, rid, attempt in [("c"*40,123,1),(ENV["GITHUB_SHA"],124,1),
                                      (ENV["GITHUB_SHA"],123,2)]:
                with self.assertRaises(ValueError):
                    reconstruct(lines, rev, rid, attempt)
            (root/NAMES[1]).write_text("{}")
            with self.assertRaises(ValueError):
                prepare(root, ENV)

    def test_log_cap_fails_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            self.fixture(root, "x"*LIMIT)
            lines = []
            with self.assertRaises(ValueError):
                emit(root, ENV, lines.append)
            self.assertEqual(lines, [])
            diagnostic(root, ENV, lines.append)
            self.assertTrue(all(len(x) < 17000 for x in lines))
            rows = [json.loads(x.split(" ",1)[1]) for x in lines
                    if x.startswith("EVIDENCE_DIAGNOSTIC ")]
            route = next(x for x in rows if x["file"] == NAMES[2])
            self.assertEqual(len(route["diagnosticOnly"]["trackStatuses"]), 16)
            browser = next(x for x in rows if x["file"] == NAMES[3])
            self.assertEqual(len(browser["diagnosticOnly"]["cases"]), 4)
            with self.assertRaises(ValueError):
                reconstruct(lines, ENV["GITHUB_SHA"], 123, 1)

    def test_large_source_summary_preserves_counts_and_full_digests(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            source = source_fixture(ENV)
            ways = source["metrics"]["externalSourceWays"]
            ways["excludedWayIds"] = {str(100000000+i): "mixed-mode" if i%2 else "not-rail"
                                       for i in range(60000)}
            ways["excludedCategories"] = {"mixed-mode": 30000, "not-rail": 30000}
            source["metrics"]["unresolvedStationAreas"] = ["osm-way-"+str(i) for i in range(10000)]
            self.fixture(root, source=source)
            raw = (root/NAMES[1]).read_bytes()
            self.assertGreater(len(canonical(source)), LIMIT)
            lines = []
            emit(root, ENV, lines.append)
            docs = reconstruct(lines, ENV["GITHUB_SHA"], 123, 1)
            result = docs[NAMES[1]]
            self.assertEqual(result["logRepresentation"], SUMMARY)
            for original, reduced in [
                (ways["excludedWayIds"], result["metrics"]["externalSourceWays"]["excludedWayIds"]),
                (source["metrics"]["unresolvedStationAreas"], result["metrics"]["unresolvedStationAreas"])]:
                self.assertEqual(reduced["count"], len(original))
                self.assertEqual(reduced["canonicalSha256"], sha(canonical(original)))
                self.assertEqual(reduced["sampleCount"], 8)
                self.assertEqual(reduced["omittedCount"], len(original)-8)
            self.assertEqual(result["metrics"]["externalSourceWays"]["excludedCategories"],
                             ways["excludedCategories"])
            self.assertEqual((root/NAMES[1]).read_bytes(), raw)
            self.assertEqual(docs[NAMES[0]]["files"][NAMES[1]]["sha256"], sha(raw))

    def test_full_route_and_failed_browser_cases_preserved(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            self.fixture(root)
            lines = []
            emit(root, ENV, lines.append)
            docs = reconstruct(lines, ENV["GITHUB_SHA"], 123, 1)
            for name in NAMES[1:]:
                self.assertEqual(docs[name], json.loads((root/name).read_bytes()))
            self.assertEqual(len(docs[NAMES[2]]["trackSamples"]),16)
            self.assertEqual(len(docs[NAMES[3]]["cases"]),4)
            self.assertIn("missing-sample", [x["status"] for x in docs[NAMES[3]]["cases"]])
            self.assertLessEqual(len(canonical(docs[NAMES[2]])), LIMIT)

    def diagnostic_row(self, lines, name):
        rows = [json.loads(x.split(" ",1)[1]) for x in lines
                if x.startswith("EVIDENCE_DIAGNOSTIC ")]
        matches = [x for x in rows if x["file"] == name]
        self.assertEqual(len(matches), 1)
        return matches[0]

    def test_verbose_success_report_roundtrip_and_failure_counters(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            make_reports(root, ENV, verbose_success=True)
            lines = []
            emit(root, ENV, lines.append)
            report = reconstruct(lines, ENV["GITHUB_SHA"], 123, 1)[NAMES[2]]
            self.assertEqual(report, json.loads((root/NAMES[2]).read_bytes()))
            self.assertEqual(sum(len(p["automatic"]) for p in report["pairs"]), 24)
            self.assertEqual(sum(len(p["historicalEdgeSelection"]) for p in report["pairs"]
                                 if isinstance(p["historicalEdgeSelection"], list)), 18)
            self.assertEqual(len(report["sourceAvailabilitySample"]["rows"]), 64)
            self.assertLessEqual(len(canonical(report)), LIMIT)
            failed = []
            diagnostic(root, ENV, failed.append)
            # The index also contains the route filename; only its own row qualifies.
            self.assertIn(NAMES[2], self.diagnostic_row(failed, NAMES[0])["diagnosticOnly"]["files"])
            row = self.diagnostic_row(failed, NAMES[2])
            self.assertEqual(row["diagnosticOnly"]["reasons"], report["reasons"])
            self.assertEqual(row["diagnosticOnly"]["sourceAvailabilityCounts"],
                             report["sourceAvailabilitySample"]["counts"])
            self.assertTrue(all(len(x) < 17000 for x in failed))
            with self.assertRaises(ValueError):
                reconstruct(failed, ENV["GITHUB_SHA"], 123, 1)

    def test_verbose_failure_counters_cap_omission_preserves_base(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            make_reports(root, ENV, verbose_success=True, reason_count=1024)
            report = json.loads((root/NAMES[2]).read_bytes())
            self.assertGreater(len(canonical(report["reasons"])), 16*1024)
            lines = []
            diagnostic(root, ENV, lines.append)
            row = self.diagnostic_row(lines, NAMES[2])
            self.assertEqual(row["rawSha256"], sha((root/NAMES[2]).read_bytes()))
            base = row["diagnosticOnly"]
            self.assertEqual(base["countersOmitted"], "bounded diagnostic size exceeded")
            self.assertNotIn("reasons", base)
            self.assertNotIn("sourceAvailabilityCounts", base)
            for key in ("coverage", "minimumThresholds", "automaticDirectionalSuccesses",
                        "historicalSelectedDirectionalSuccesses"):
                self.assertEqual(base[key], report[key])
            self.assertEqual(len(base["pairStatuses"]), len(report["pairs"]))
            self.assertEqual(len(base["trackStatuses"]), len(report["trackSamples"]))
            self.assertTrue(all(len(x) < 17000 for x in lines))
            with self.assertRaises(ValueError):
                reconstruct(lines, ENV["GITHUB_SHA"], 123, 1)

    def test_no_upload_workflow_and_exact_branch(self):
        workflow = (ROOT/".github/workflows/browser.yml").read_text()
        self.assertNotIn("actions/upload-artifact", workflow)
        self.assertNotIn("actions/cache", workflow)
        self.assertIn("inputs.mode == 'ephemeral'", workflow)
        self.assertIn("refs/heads/dev-fresh-ephemeral-87", workflow)
        self.assertIn("inputs.free_storage_confirmed == false", workflow)
        self.assertIn("inputs.ephemeral_review_confirmed == true", workflow)
        self.assertIn(".run_attempt == 1", workflow)
        self.assertIn("tools/stage_review_evidence.py finalize", workflow)
        self.assertIn("tools/ephemeral_stage_report.py", workflow)
        self.assertIn('test "$FRESH_BROWSER_STATUS" = 0', workflow)


if __name__ == "__main__":
    unittest.main()
