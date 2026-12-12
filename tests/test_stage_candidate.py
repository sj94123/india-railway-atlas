import pathlib
import sys
import tempfile
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "tools"))
from stage_candidate import (source_urls, provider_checksum, md5, inventory, write,
                             verify_bundle, expected_files, digest)

class Candidate(unittest.TestCase):
    def test_provider(self):
        name = "india-261210.osm.pbf"
        self.assertTrue(source_urls(name)[1].endswith(name + ".md5"))
        for bad in ("india-latest.osm.pbf", "../india-261210.osm.pbf", "india-261299.osm.pbf"):
            with self.assertRaises(ValueError):
                source_urls(bad)
        self.assertEqual(provider_checksum("a"*32 + "  " + name + "\n", name), "a"*32)
        for bad in ("a"*32 + "  wrong.pbf\n", "a"*32 + "  " + name + "\nextra", "x"*32 + "  " + name):
            with self.assertRaises(ValueError):
                provider_checksum(bad, name)
        with tempfile.TemporaryDirectory() as tmp:
            p = pathlib.Path(tmp) / "bytes"
            p.write_bytes(b"abc")
            self.assertEqual(md5(p), "900150983cd24fb0d6963f7d28e17f72")

    def test_binding_integrity_only(self):
        # Synthetic metadata exercises the preflight, not a real staging run.
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            snap = root / "snapshot"; snap.mkdir()
            name = "india-261210.osm.pbf"
            url, checksum_url = source_urls(name)
            rev, base_rev = "1"*40, "2"*40
            sha, filt = "a"*64, "b"*64
            base = {n: "c"*64 for n in ("manifest.json","stations.json","station-audit.json","overview.json","20_75.json")}
            m = {"topologySchemaVersion":2,"prototype":True,"fixture":False,"stations":1,"cells":["20_75"],
                 "inputEvidence":{"filteredInputSha256":filt,"filteredInputBytes":11},
                 "baseline":{"commit":base_rev,"manifestSha256":base["manifest.json"],"stationsSha256":base["stations.json"]}}
            for n in expected_files(m):
                (root / n).write_text("{}")
            (root / "provider.md5").write_text("d"*32 + "  " + name + "\n")
            def replace(path,obj):
                path.unlink(); write(path,obj)
            replace(snap/"manifest.json",m)
            replace(root/"filter-evidence.json",{"fixture":False,"upstream":{"url":url,"sha256":sha,"bytes":22},
                    "filtered":{"sha256":filt,"bytes":11}})
            replace(root/"source-validation.json",{"externalSourceWays":{},"stations":1})
            replace(root/"coverage.json",{"baselineCommit":base_rev,"baselineSha256":{k:v for k,v in base.items()
                   if k in ("manifest.json","20_75.json")}})
            binding={"schemaVersion":1,"status":"staged-not-accepted","candidateCommit":rev,"baselineCommit":base_rev,
                     "baselineSha256":base,"source":{"filename":name,"url":url,"checksumUrl":checksum_url,
                     "providerMd5":"d"*32,"providerMd5Verified":True,"sha256":sha,"bytes":22},"files":inventory(root)}
            path=root/"candidate-binding.json";write(path,binding)
            reviewed=digest(path)
            verify=lambda:verify_bundle(root,reviewed,revision=rev,baseline_revision=base_rev)
            verify()
            with self.assertRaisesRegex(ValueError,"digest mismatch"):
                verify_bundle(root,"0"*64,revision=rev,baseline_revision=base_rev)
            (root/"extra").write_text("unexpected")
            with self.assertRaisesRegex(ValueError,"file set"):
                verify()
            (root/"extra").unlink()
            (snap/"stations.json").write_text("modified")
            with self.assertRaisesRegex(ValueError,"hash mismatch"):
                verify()
            (snap/"stations.json").write_text("{}")
            m["fixture"]=True
            replace(snap/"manifest.json",m)
            binding["files"]=inventory(root);replace(path,binding)
            with self.assertRaisesRegex(ValueError,"nonfixture"):
                verify_bundle(root,digest(path),revision=rev,baseline_revision=base_rev)

if __name__=="__main__":
    unittest.main()
