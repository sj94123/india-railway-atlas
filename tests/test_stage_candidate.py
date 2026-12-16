import copy
import hashlib
import json
import os
import pathlib
import shutil
import subprocess
import textwrap
import sys
import tempfile
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "tools"))
from stage_candidate import (PINNED_BASELINE, source_urls, provider_checksum, md5, inventory, write,
                             verify_bundle, expected_files, digest, canonical_json)
from filter_railway import EXPRESSIONS, reconcile_stop_areas
from association_claims import station_claims
from raw_stop_incidence import collect_incidence, explicit_stop_ids
from stage_candidate import incidence_binding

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

    def test_explicit_claims_are_not_anchors(self):
        stations = [{"id":1,"osm_type":"node"},{"id":"osm-way-1","osm_type":"way"}]
        audit = {"duplicate_representations_removed":[]}
        rel = {"id":7,"version":2,"type":"r","tags":{"type":"public_transport","public_transport":"stop_area","train":"yes"},
               "members":[{"type":"n","id":1,"role":"station"},{"type":"n","id":2,"role":"stop_entry_only"}]}
        members = {"n1":{"type":"n","id":1,"version":1,"tags":{"railway":"station"},"location":[77,22]},
                   "n2":{"type":"n","id":2,"version":3,"tags":{"public_transport":"stop_position","train":"yes"},"location":[77,22]},
                   "w1":{"type":"w","id":1,"version":1,"tags":{"railway":"station"},"nodes":[1,2]}}
        def claims(relations, members=members, stations=stations, audit=audit):
            rs = {r["id"]:r for r in relations}
            required = {m["type"]+str(m["id"]) for r in relations for m in r["members"]}
            records = {k:v for k,v in members.items() if k in required}
            e = {"upstream":{"sha256":"a"*64},"filtered":{"sha256":"b"*64},
                 "stopAreaInventory":reconcile_stop_areas(rs,rs,records,records)}
            return station_claims(e,stations,audit)
        report = claims([rel])
        self.assertEqual(report["counts"],{"explicit-claim-pending-incidence":1})
        self.assertNotIn("osm-way-1",report["stations"])
        self.assertFalse(report["createsGraphEdges"])
        self.assertFalse(report["officialVerification"])
        row = report["stations"]["1"]
        self.assertEqual(row["claims"][0]["stopMembers"][0]["role"],"stop_entry_only")
        self.assertNotIn("anchors",row)
        other = copy.deepcopy(rel);other["id"]=8;other["members"][0]["type"]="w"
        result = claims([rel,other])
        self.assertEqual(result["counts"],{"unresolved":2})
        self.assertIn("multiple-relation-stop-claim",result["stations"]["1"]["reasons"])
        result = claims([rel],stations=stations[1:],audit={"duplicate_representations_removed":[{"removed":1,"kept":"osm-way-1"}]})
        self.assertIn("unreviewed-dedup-alias",result["stations"]["osm-way-1"]["reasons"])
        for tags, reason in [({"bus":"yes"},"mode-unresolved-or-mixed"),({"type":"route"},"invalid-relation-type")]:
            bad = copy.deepcopy(rel);bad["tags"].update(tags)
            self.assertIn(reason,claims([bad])["stations"]["1"]["reasons"])
        result = claims([rel],members={"n1":members["n1"]})
        self.assertIn("missing-source-member",result["stations"]["1"]["reasons"])
        self.assertEqual(claims([rel],stations=[])["unmappedRelationCount"],1)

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
            # Synthetic direct member, typed-ID namespace, and an explicitly missing source ref.
            policy = {"version":3,"expressions":list(EXPRESSIONS),"includeReferencedObjects":True,
                      "role":"broad-acquisition","eligibleOutputPolicyVersion":2}
            rel = {"type":"r","id":1,"version":2,"tags":{"type":"public_transport","public_transport":"stop_area"},
                   "members":[{"type":"n","id":1,"role":"stop"},{"type":"w","id":1,"role":"platform"},
                              {"type":"n","id":9,"role":"stop_exit_only"}]}
            members = {"n1":{"type":"n","id":1,"version":1,"tags":{"train":"yes"},"location":[77.0,22.0]},
                       "w1":{"type":"w","id":1,"version":1,"tags":{"bus":"yes"},"nodes":[1,2]}}
            filter_evidence = {"schemaVersion":1,"fixture":False,"policy":policy,
                    "policySha256":hashlib.sha256(canonical_json(policy).encode()).hexdigest(),
                    "stopAreaInventory":reconcile_stop_areas({1:rel},{1:rel},members,members),
                    "upstream":{"url":url,"sha256":sha,"bytes":22,"replicationTimestamp":"2026-12-10T00:00:00Z"},
                    "filtered":{"sha256":filt,"bytes":11}}
            replace(root/"filter-evidence.json",filter_evidence)
            stations = [{"id":1,"osm_type":"node"}]
            audit = {"duplicate_representations_removed":[]}
            replace(snap/"stations.json",stations)
            replace(snap/"station-audit.json",audit)
            m["stationAssociationClaims"] = station_claims(filter_evidence,stations,audit)
            raw_report = collect_incidence(explicit_stop_ids(filter_evidence["stopAreaInventory"]), [(10,1,{"railway":"rail"},[1,2])])
            from raw_stop_incidence import routing_incidence
            m["stationRoutingIncidence"] = routing_incidence(raw_report,m["stationAssociationClaims"])
            replace(snap/"manifest.json",m)
            replace(snap/"20_75.json",[{"id":10,"run":0,"tags":{"railway":"rail"},"geometry":[{"nodeId":"1","vertexIndex":0},{"nodeId":"2","vertexIndex":1}]}])
            replace(snap/"way-audit.json",{"10":{"vertices":2,"runs":[[0,2]]}})
            incidence = incidence_binding(raw_report,filter_evidence,snap,m)
            replace(root/"raw-stop-incidence.json",incidence)
            from restriction_parity import resource_binding
            m["restrictionEvidenceVersion"] = 1
            # Deliberately synthetic metadata: this test verifies binding integrity only.
            m["rawWayParity"] = {"version":1,"graphWays":1,"acquiredAndGraphWays":1,"rawWaySetSha256":"e"*64}
            m.update(resource_binding(snap,m))
            replace(snap/"manifest.json",m)
            replace(root/"source-validation.json",{"externalSourceWays":{"includedWays":1},"stations":1})
            replace(root/"coverage.json",{"baselineCommit":base_rev,"baselineSha256":{k:v for k,v in base.items()
                   if k in ("manifest.json","20_75.json")}})
            binding={"schemaVersion":1,"status":"staged-not-accepted","candidateCommit":rev,"baselineCommit":base_rev,
                     "baselineSha256":base,"builtAt":"2026-12-12T00:00:00Z","source":{"filename":name,"url":url,"checksumUrl":checksum_url,
                     "providerMd5":"d"*32,"providerMd5Verified":True,"sha256":sha,"bytes":22,"replicationTimestamp":"2026-12-10T00:00:00Z"},"files":inventory(root)}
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
            replace(snap/"stations.json",stations)
            # A rebound outer inventory is not evidence of the marked resource bytes.
            old_overview=(snap/"overview.json").read_bytes()
            (snap/"overview.json").write_bytes(b"[]")
            binding["files"]=inventory(root);replace(path,binding)
            with self.assertRaisesRegex(ValueError,"restriction resource binding mismatch"):
                verify_bundle(root,digest(path),revision=rev,baseline_revision=base_rev)
            (snap/"overview.json").write_bytes(old_overview)
            # Rebound manifest cannot invent association evidence.
            bad_manifest = copy.deepcopy(m)
            bad_manifest["stationAssociationClaims"]["relationCount"] = 99
            replace(snap/"manifest.json",bad_manifest)
            binding["files"]=inventory(root);replace(path,binding)
            with self.assertRaisesRegex(ValueError,"station association claim reconciliation mismatch"):
                verify_bundle(root,digest(path),revision=rev,baseline_revision=base_rev)
            replace(snap/"manifest.json",m)
            # Rebind file and binding digests for every semantic adversary.
            # A hash mismatch alone must not be the reason for rejection.
            def reject(change, message):
                bad = copy.deepcopy(filter_evidence)
                change(bad)
                replace(root/"filter-evidence.json",bad)
                binding["files"]=inventory(root);replace(path,binding)
                with self.assertRaisesRegex(ValueError,message):
                    verify_bundle(root,digest(path),revision=rev,baseline_revision=base_rev)
            reject(lambda e:e.pop("policy"),"acquisition policy v3 mismatch")
            def old_policy(e):
                e["policy"]["version"]=2
                e["policySha256"]=hashlib.sha256(canonical_json(e["policy"]).encode()).hexdigest()
            reject(old_policy,"acquisition policy v3 mismatch")
            reject(lambda e:e.update(policySha256="0"*64),"acquisition policy digest mismatch")
            reject(lambda e:e.pop("stopAreaInventory"),"missing stop-area inventory")
            reject(lambda e:e["stopAreaInventory"].update(filteredRelationCount=0),"inventory reconciliation mismatch")
            reject(lambda e:e["stopAreaInventory"].update(rawTypedMemberCount=True),"inventory reconciliation mismatch")
            reject(lambda e:e["stopAreaInventory"]["coverageCategories"].update({"train-only-signal":1}),"inventory reconciliation mismatch")
            reject(lambda e:e["stopAreaInventory"]["relationSummaries"][0].update(missingFromSource=[]),"inventory reconciliation mismatch")
            reject(lambda e:e["stopAreaInventory"]["memberInventory"].pop("w1"),"inventory reconciliation mismatch")
            reject(lambda e:e["stopAreaInventory"]["memberInventory"]["n1"].update(id=2),"typed member key mismatch")
            reject(lambda e:e["stopAreaInventory"]["relations"][0]["members"].reverse(),"inventory reconciliation mismatch")
            reject(lambda e:e["stopAreaInventory"]["relations"].append(rel),"duplicate or non-stop-area relation")
            reject(lambda e:e["stopAreaInventory"]["memberInventory"].update(n2=members["n1"]),"unrequested typed stop-area member")
            replace(root/"filter-evidence.json",filter_evidence)
            binding["files"]=inventory(root);replace(path,binding)
            verify_bundle(root,digest(path),revision=rev,baseline_revision=base_rev)
            # Even if all affected bundle hashes are rebound, altered raw tags
            # must not contradict emitted graph metadata.
            bad_incidence = copy.deepcopy(incidence)
            bad_incidence["report"]["nodes"]["1"][0]["tags"]["railway"] = "construction"
            replace(root/"raw-stop-incidence.json",bad_incidence)
            binding["files"]=inventory(root);replace(path,binding)
            with self.assertRaisesRegex(ValueError,"classification tag mismatch"):
                verify_bundle(root,digest(path),revision=rev,baseline_revision=base_rev)
            bad_incidence = copy.deepcopy(incidence)
            bad_incidence["reconciliation"]["automaticAnchorsEstablished"] = 1
            replace(root/"raw-stop-incidence.json",bad_incidence)
            binding["files"]=inventory(root);replace(path,binding)
            with self.assertRaisesRegex(ValueError,"raw incidence binding mismatch"):
                verify_bundle(root,digest(path),revision=rev,baseline_revision=base_rev)
            replace(root/"raw-stop-incidence.json",incidence)
            m["fixture"]=True
            replace(snap/"manifest.json",m)
            binding["files"]=inventory(root);replace(path,binding)
            with self.assertRaisesRegex(ValueError,"nonfixture"):
                verify_bundle(root,digest(path),revision=rev,baseline_revision=base_rev)

class StagingIntegration(unittest.TestCase):
    def test_real_fixture_pipeline_and_release_guards(self):
        import osmium
        root = pathlib.Path(__file__).resolve().parents[1]
        revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=root, text=True).strip()
        cli = [sys.executable, str(root / "tools/stage_candidate.py")]
        with tempfile.TemporaryDirectory() as tmp:
            tmp = pathlib.Path(tmp)
            raw = tmp / "raw.osm.pbf"
            name = "india-200102.osm.pbf"
            source = tmp / name
            with osmium.SimpleWriter(str(raw)) as writer:
                for nid in range(1, 7):
                    tags = ({"railway":"station", "name":"Synthetic endpoint "+str(nid), "ref":"FIX"+str(nid)}
                            if nid in (1, 3) else {"public_transport":"stop_position","train":"yes"} if nid == 2 else {})
                    writer.add_node(osmium.osm.mutable.Node(id=nid, version=1, location=(77.0+nid*.001,22.0), tags=tags))
                for wid, nodes, tags in [(101,[1,2,3],{"railway":"rail","gauge":"1676","oneway":"-1","maxspeed:forward":"80","foot":"no"}),
                                         (102,[3,4],{"disused:railway":"rail"}),
                                         (103,[5,6],{"highway":"residential"})]:
                    writer.add_way(osmium.osm.mutable.Way(id=wid,nodes=nodes,tags=tags))
                writer.add_relation(osmium.osm.mutable.Relation(id=701,version=1,
                    tags={"type":"public_transport","public_transport":"stop_area","train":"yes"},
                    members=[("n",1,"station"),("n",2,"stop")]))
            subprocess.run(["osmium","cat",str(raw),"-o",str(source),
                            "--output-header=osmosis_replication_timestamp=2020-01-02T03:04:05Z"],check=True)
            checksum = tmp / "local.md5"
            def command(output, rev=revision):
                return cli + ["stage","--fixture","--source",str(source),"--checksum",str(checksum),
                              "--name",name,"--output",str(output),"--revision",rev]
            def fail(args, message):
                p = subprocess.run(args,cwd=root,capture_output=True,text=True)
                self.assertNotEqual(p.returncode,0,p.stdout+p.stderr)
                self.assertIn(message,p.stdout+p.stderr)
            checksum.write_text("0"*32+"  "+name+"\n")
            fail(command(tmp/"bad-checksum"),"provider MD5 mismatch")
            self.assertFalse((tmp/"bad-checksum").exists())
            checksum.write_text(md5(source)+"  "+name+"\n")
            fail(command(tmp/"wrong-revision","0"*40),"candidate checkout revision mismatch")
            self.assertFalse((tmp/"wrong-revision").exists())
            out = tmp/"staged"
            subprocess.run(command(out),cwd=root,check=True)
            bundle = out/"bundle"
            binding_path = bundle/"candidate-binding.json"
            reviewed = digest(binding_path)
            binding = json.loads(binding_path.read_text())
            manifest = json.loads((bundle/"snapshot/manifest.json").read_text())
            filter_evidence = json.loads((bundle/"filter-evidence.json").read_text())
            validation = json.loads((bundle/"source-validation.json").read_text())
            coverage = json.loads((bundle/"coverage.json").read_text())
            self.assertEqual(binding["status"],"fixture-not-promotable")
            self.assertEqual(binding["source"]["replicationTimestamp"],"2020-01-02T03:04:05Z")
            self.assertNotEqual(binding["builtAt"],binding["source"]["replicationTimestamp"])
            self.assertTrue(manifest["fixture"])
            self.assertTrue(filter_evidence["fixture"])
            self.assertIsNone(filter_evidence["upstream"]["url"])
            self.assertIsNone(binding["source"]["url"])
            self.assertFalse(binding["source"]["providerMd5Verified"])
            self.assertTrue(binding["source"]["localFixtureChecksumVerified"])
            self.assertEqual(manifest["stations"],2)
            self.assertEqual(manifest["stationAssociationClaims"]["counts"],{"explicit-claim-pending-incidence":1})
            self.assertEqual(manifest["stationAssociationClaims"]["stations"]["1"]["claims"][0]["stopMembers"][0]["nodeId"],"2")
            incidence = json.loads((bundle/"raw-stop-incidence.json").read_text())
            self.assertEqual(incidence["reconciliation"]["rawStopOccurrences"],1)
            self.assertEqual(incidence["reconciliation"]["emittedStopOccurrences"],1)
            self.assertEqual(incidence["reconciliation"]["coverage"]["stationCount"],2)
            self.assertEqual(incidence["reconciliation"]["coverage"]["counts"]["no-retained-explicit-claim"],1)
            self.assertEqual(validation["externalSourceWays"]["includedWays"],2)
            self.assertEqual(manifest["restrictionEvidenceVersion"],1)
            # Independent literal expected values, not the production projection regex.
            raw_expected={"101":[{"railway":"rail","gauge":"1676","oneway":"-1","maxspeed:forward":"80","foot":"no"},[1,2,3]],
                          "102":[{"disused:railway":"rail"},[3,4]]}
            encode=lambda obj: json.dumps(obj,ensure_ascii=False,sort_keys=True,separators=(",",":")).encode("utf-8")
            hashed={k:hashlib.sha256(encode(v)).hexdigest() for k,v in raw_expected.items()}
            self.assertEqual(manifest["rawWayParity"],{"version":1,"graphWays":2,"acquiredAndGraphWays":2,"rawWaySetSha256":hashlib.sha256(encode(hashed)).hexdigest()})
            tiles=[json.loads((bundle/"snapshot"/(k+".json")).read_text()) for k in manifest["cells"]]
            actual=[w for group in tiles for w in group if w["id"]==101]
            self.assertTrue(actual)
            for w in actual:
                self.assertEqual(w["tags"],raw_expected["101"][0])
                self.assertEqual([int(p["nodeId"]) for p in w["geometry"]],[1,2,3])
            self.assertEqual(manifest["stationRoutingIncidence"]["nodes"]["2"][0]["tags"],raw_expected["101"][0])
            names=sorted(["stations.json","overview.json"]+[k+".json" for k in manifest["cells"]])
            hashes={n:hashlib.sha256((bundle/"snapshot"/n).read_bytes()).hexdigest() for n in names}
            self.assertEqual(manifest["restrictionResourceHashes"],hashes)
            self.assertEqual(manifest["restrictionResourceSetSha256"],hashlib.sha256(encode(hashes)).hexdigest())
            self.assertEqual(coverage["candidateMappedWayCount"],2)
            self.assertEqual(coverage["baselineWayCount"],62856)
            def verify(path=bundle, sha=reviewed, rev=revision, base=PINNED_BASELINE, fixture=True):
                return cli+["verify","--bundle",str(path),"--binding-sha256",sha,
                            "--revision",rev,"--baseline-revision",base]+(["--allow-fixture"] if fixture else [])
            subprocess.run(verify(),cwd=root,check=True)
            from stage_review_evidence import source_review
            source_review(bundle, out/"rail.osm.pbf", tmp/"source-review.json", revision, fixture=True)
            review = json.loads((tmp/"source-review.json").read_text())
            self.assertTrue(review["fixture"])
            self.assertEqual(review["bindingSha256"], reviewed)
            self.assertEqual(review["metrics"], validation)
            self.assertEqual(review["filteredInputSha256"], manifest["inputEvidence"]["filteredInputSha256"])
            with self.assertRaises(ValueError):
                source_review(bundle, source, tmp/"wrong-source-review.json", revision, fixture=True)
            with self.assertRaises(ValueError):
                source_review(bundle, out/"rail.osm.pbf", tmp/"forbidden-fixture-review.json", revision)
            fail(verify(fixture=False),"fixture bundle rejected")
            fail(verify(sha="0"*64),"reviewed binding digest mismatch")
            fail(verify(rev="0"*40),"wrong staged revisions")
            fail(verify(base="0"*40),"wrong staged revisions")
            fail(command(out),"fresh output outside checkout")
            for label, filename, payload in [
                ("tamper","snapshot/stations.json",b"[]"),
                ("missing","snapshot/overview.json",None),
                ("mixed","snapshot/"+manifest["cells"][0]+".json",
                 (root/"data/manifest.json").read_bytes()),
                ("checksum","provider.md5",b"wrong")
            ]:
                broken=tmp/label
                shutil.copytree(bundle,broken)
                p=broken/filename
                if payload is None:
                    p.unlink()
                else:
                    p.write_bytes(payload)
                fail(verify(broken),"bundle file set or hash mismatch")
            # Rebinding bytes does not make inconsistent source evidence valid.
            broken=tmp/"rebound"
            shutil.copytree(bundle,broken)
            e=broken/"filter-evidence.json"
            obj=json.loads(e.read_text());obj["filtered"]["sha256"]="0"*64
            e.unlink();write(e,obj)
            bp=broken/"candidate-binding.json"
            obj=json.loads(bp.read_text());obj["files"]=inventory(broken)
            bp.unlink();write(bp,obj)
            fail(verify(broken,digest(bp)),"source/filter/snapshot binding mismatch")
            # Execute the actual embedded legacy release validator, not a copy.
            release=(root/".github/workflows/railway-data.yml").read_text()
            code=textwrap.dedent(release.split("          python - <<'PY'\n",1)[1].split("          PY\n",1)[0])
            env={**os.environ,"RUNNER_TEMP":str(bundle)}
            p=subprocess.run([sys.executable,"-c",code],env=env,capture_output=True,text=True)
            self.assertNotEqual(p.returncode,0)
            self.assertIn("Only legacy production snapshots supported",p.stderr)
            self.assertIn("contents: read",release)
            self.assertIn("persist-credentials: false",release)
            self.assertIn("Legacy rebuild/publication disabled",release)
            browser=(root/".github/workflows/browser.yml").read_text()
            stage=browser.split("\n  stage:\n",1)[1]
            self.assertIn("github.event_name == 'workflow_dispatch'",stage)
            self.assertIn("inputs.mode == 'stage'",stage)
            self.assertIn("inputs.stage_review_confirmed == true",stage)
            self.assertIn("inputs.free_storage_confirmed == true",stage)
            self.assertIn("github.ref == 'refs/heads/dev-p0-integrated'",stage)
            self.assertNotIn("refs/heads/p1-topology-contract",stage)
            self.assertIn('.head_branch == "dev-p0-integrated"',stage)
            self.assertIn('test "$CANDIDATE_SHA" = "$GITHUB_SHA"',stage)
            self.assertIn('.head_sha == $sha',stage)
            self.assertIn("contents: read",browser)
            self.assertIn("persist-credentials: false",stage)
            self.assertNotIn("--fixture",stage)
            self.assertNotIn("git push",stage)
            self.assertEqual(subprocess.check_output(
                ["git","status","--porcelain","--untracked-files=no"],cwd=root,text=True),"")
            print("Real PBF filter/extract/reconcile/bundle/verify and legacy rejection passed; fixture never promotable")

if __name__=="__main__":
    unittest.main()
