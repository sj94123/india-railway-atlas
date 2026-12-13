"""Actual pyosmium PBF -> isolated v2 extractor smoke test, never writes data/."""
import gzip
import copy
import shutil
import json
import pathlib
import subprocess
import sys
import tempfile
import unittest
import osmium

ROOT=pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"tools"))
from topology_snapshot import validate, build_overview

class ExtractTopology(unittest.TestCase):
    def test_actual_pbf(self):
        with tempfile.TemporaryDirectory() as tmp:
            base=pathlib.Path(tmp)
            source=base/"synthetic.osm.pbf"
            out=base/"v2"
            # Synthetic IDs/geometry only. Node 999 is deliberately absent.
            with osmium.SimpleWriter(str(source)) as writer:
                for nid,lon,lat,tags in [
                    (1,77.9,22.1,{"railway":"station","ref":"ZZX","name":"Fixture A"}),
                    (2,78.1,22.1,{}),
                    (3,78.2,22.1,{}),
                    (4,78.3,22.1,{}),
                    (5,78.1,22.1,{}),
                    (6,78.1,22.2,{}),
                    (7,77.901,22.101,{"railway":"station","ref":"ZZX","name":"Fixture B"}),
                    (9007199254740993,78.4,22.1,{})
                ]:
                    writer.add_node(osmium.osm.mutable.Node(id=nid,location=(lon,lat),tags=tags))
                for wid,nodes,tags in [
                    (10,[1,2,999,3,4],{"railway":"rail","gauge":"1676","bridge":"yes","layer":"1"}),
                    (11,[5,6],{"railway":"rail","gauge":"1000","tunnel":"yes","layer":"-1"}),
                    (12,[2,3],{"railway":"rail","service":"crossover","gauge":"1676;1000"}),
                    (13,[3,4],{"railway":"rail","service":"siding"}),
                    (14,[4,9007199254740993],{"railway":"rail","disused:railway":"rail","abandoned":"yes"}),
                    (15,[1,999,3],{"railway":"rail"}),
                ]:
                    writer.add_way(osmium.osm.mutable.Way(id=wid,nodes=nodes,tags=tags))
            subprocess.run([sys.executable,str(ROOT/"scripts/extract.py"),str(source),
                "--topology-v2","--fixture","--output",str(out)],check=True,cwd=ROOT)
            load=lambda name:json.loads((out/name).read_text())
            manifest=load("manifest.json")
            self.assertEqual(manifest["topologySchemaVersion"],2)
            self.assertTrue(manifest["fixture"])
            self.assertTrue(manifest["prototype"])
            self.assertEqual(manifest["source"],"Synthetic test fixture (not railway data)")
            a=manifest["topologyAudit"]
            self.assertEqual(a["invalid_vertices"],2)
            self.assertEqual(a["dropped_edges"],4)
            self.assertEqual(a["affected_ways"],2)
            self.assertEqual(a["ways_without_runs"],1)
            records={}
            copies=0
            raw_bytes=gzip_bytes=0
            for cell in manifest["cells"]:
                raw=(out/(cell+".json")).read_bytes()
                raw_bytes+=len(raw)
                gzip_bytes+=len(gzip.compress(raw,mtime=0))
                for way in json.loads(raw):
                    key=(way["id"],way["run"])
                    if key in records:
                        self.assertEqual(records[key],way)
                        copies+=1
                    records[key]=way
            self.assertGreater(copies,0)
            self.assertEqual(set(records),{(10,0),(10,3),(11,0),(12,0),(14,0)})
            self.assertEqual(sum(manifest["ways"].values()),len(records))
            self.assertEqual([p["vertexIndex"] for p in records[10,3]["geometry"]],[3,4])
            self.assertEqual([p["nodeId"] for p in records[10,0]["geometry"]],["1","2"])
            self.assertEqual(records[11,0]["geometry"][0]["nodeId"],"5")
            self.assertEqual(records[14,0]["geometry"][-1]["nodeId"],"9007199254740993")
            self.assertEqual(records[10,0]["tags"]["bridge"],"yes")
            self.assertEqual(records[11,0]["tags"]["tunnel"],"yes")
            self.assertEqual(records[11,0]["tags"]["layer"],"-1")
            self.assertEqual(records[12,0]["tags"]["service"],"crossover")
            self.assertEqual(records[14,0]["tags"]["disused:railway"],"rail")
            self.assertEqual(records[14,0]["tags"]["abandoned"],"yes")
            audit=load("station-audit.json")
            self.assertEqual(audit["sourceStationCandidates"],{"1":"node","7":"node"})
            self.assertEqual(audit["rejectedStationIds"],{})
            self.assertEqual(len(audit["duplicate_representations_removed"]),1)
            merge=audit["duplicate_representations_removed"][0]
            self.assertEqual(merge["kept_raw"]["tags"]["name"],"Fixture A")
            self.assertEqual(merge["removed_raw"]["tags"]["name"],"Fixture B")
            self.assertEqual(merge["conflicting_tags"]["name"],{"kept":"Fixture A","removed":"Fixture B"})
            # Validate actual extractor output, not a hand-authored v2 snapshot.
            subprocess.run([sys.executable,str(ROOT/"tools/topology_snapshot.py"),str(out),
                "--allow-prototype","--allow-fixture","--write-overview"],check=True,cwd=ROOT)
            overview,metrics=validate(out,allow_prototype=True,allow_fixture=True)
            external=validate(out,allow_prototype=True,allow_fixture=True,filtered_input=source)[1]
            source_ways=external.pop("externalSourceWays")
            self.assertEqual(external,metrics)
            self.assertEqual(source_ways["includedWays"],5)
            self.assertEqual(source_ways["excludedCategories"],{"service:siding:rail":1})
            self.assertEqual(source_ways["includedCategories"],{"rail":4,"rail|disused:railway":1})
            self.assertEqual(metrics["runs"],5)
            self.assertEqual(metrics["sourceWaysWithRuns"],4)
            self.assertEqual(metrics["edges"],5)
            self.assertEqual({(w["id"],w["run"]) for w in overview},set(records))
            self.assertEqual([w["run"] for w in overview if w["id"]==10],[0,3])
            with self.assertRaisesRegex(ValueError,"promotion"):
                validate(out)
            with self.assertRaisesRegex(ValueError,"fixture rejected"):
                validate(out,allow_prototype=True)
            def mutate(name, edit, error):
                broken=base/name
                shutil.copytree(out,broken)
                edit(broken)
                with self.assertRaisesRegex(ValueError,error):
                    validate(broken,allow_prototype=True,allow_fixture=True)
            def change(root, name, fn):
                path=root/name
                obj=json.loads(path.read_text())
                fn(obj)
                path.write_text(json.dumps(obj))
            cell="22_78.json"
            def omitted(root):
                change(root,cell,lambda rows: rows.__setitem__(slice(None),[w for w in rows if (w["id"],w["run"])!=(10,0)]))
            mutate("omitted",omitted,"tile membership")
            mutate("duplicate",lambda root:change(root,cell,lambda rows:rows.append(copy.deepcopy(rows[0]))),"duplicate run")
            mutate("legacy",lambda root:change(root,cell,lambda rows:rows[0].pop("run")),"mixed legacy")
            mutate("mixed-vertices",lambda root:change(root,cell,lambda rows:rows[0]["geometry"][0].pop("nodeId")),"node ID")
            mutate("indices",lambda root:change(root,cell,lambda rows:rows[0]["geometry"][1].__setitem__("vertexIndex",99)),"nonadjacent")
            mutate("conflicting-copy",lambda root:change(root,cell,lambda rows:next(w for w in rows if (w["id"],w["run"])==(10,0))["tags"].__setitem__("gauge","1000")),"conflicting tile copies")
            mutate("node-conflict",lambda root:change(root,cell,lambda rows:next(w for w in rows if w["id"]==12)["geometry"][0].__setitem__("lat",22.15)),"conflicting coordinates")
            mutate("overview-loss",lambda root:change(root,"overview.json",lambda rows:rows.pop()),"overview differs")
            mutate("manifest-version",lambda root:change(root,"manifest.json",lambda m:m.__setitem__("topologySchemaVersion",1)),"expected v2")
            def alter_split(root, fn):
                # Mutate all copies and rebuild overview; do not rely on stale overview.
                changed={}
                for tile in manifest["cells"]:
                    path=root/(tile+".json")
                    rows=json.loads(path.read_text())
                    for row in rows:
                        if row["id"]==10 and row["run"]==3:
                            fn(row)
                        changed[row["id"],row["run"]]=row
                    path.write_text(json.dumps(rows))
                (root/"overview.json").write_text(json.dumps(build_overview(changed)))
            def external_attack(name, edit, message):
                root=base/name
                shutil.copytree(out,root)
                m=json.loads((root/"manifest.json").read_text())
                a=json.loads((root/"way-audit.json").read_text())
                changed={}
                for tile in m["cells"]:
                    path=root/(tile+".json")
                    rows=json.loads(path.read_text())
                    rows=[row for row in rows if edit(row)]
                    self.assertTrue(rows)
                    path.write_text(json.dumps(rows))
                    for row in rows:
                        changed[row["id"],row["run"]]=row
                if name=="omitted-way":
                    del a["11"]
                    m["ways"]["rail"]-=1
                    for field in ("source_ways","emitted_runs"):
                        m["topologyAudit"][field]-=1
                elif name=="omitted-zero-run":
                    del a["15"]
                    for field, n in {"source_ways":1,"invalid_vertices":1,
                        "affected_ways":1,"ways_without_runs":1,"dropped_edges":2,
                        "singleton_runs":2}.items():
                        m["topologyAudit"][field]-=n
                (root/"manifest.json").write_text(json.dumps(m))
                (root/"way-audit.json").write_text(json.dumps(a))
                (root/"overview.json").write_text(json.dumps(build_overview(changed)))
                validate(root,allow_prototype=True,allow_fixture=True)
                with self.assertRaisesRegex(ValueError,message):
                    validate(root,allow_prototype=True,allow_fixture=True,filtered_input=source)

            external_attack("omitted-way",lambda row:row["id"]!=11,
                            "independent source way missing")
            external_attack("omitted-zero-run",lambda row:True,
                            "independent source way missing")
            def substitute_node(row):
                if row["id"]==11:
                    row["geometry"][0]["nodeId"]="555"
                return True
            def substitute_tag(row):
                if row["id"]==11:
                    row["tags"]["gauge"]="1676"
                return True
            external_attack("substituted-node",substitute_node,"independent source way fields")
            external_attack("substituted-tag",substitute_tag,"independent source way fields")
            mutate("way-tag-conflict",lambda root:alter_split(root,lambda row:row["tags"].__setitem__("gauge","1000")),"source way tags")
            def adjacent(row):
                row["run"]=2
                for p in row["geometry"]:
                    p["vertexIndex"]-=1
            mutate("adjacent-split",lambda root:alter_split(root,adjacent),"adjacent split")
            mutate("per-way-audit",lambda root:change(root,"way-audit.json",lambda rows:rows["10"]["invalid"].clear()),"per-way run audit")
            self.assertEqual(load("way-audit.json")["10"],{"vertices":5,"invalid":[2],"runs":[[0,2],[3,2]]})
            mutate("missing-input-evidence",lambda root:change(root,"manifest.json",lambda m:m.pop("inputEvidence")),"input evidence")
            mutate("missing-raw",lambda root:change(root,"station-audit.json",lambda a:a.pop("rawRecords")),"station records")
            mutate("raw-id-mismatch",lambda root:change(root,"station-audit.json",lambda a:a["rawRecords"][1].__setitem__("id",99)),"source station accounting")
            mutate("merge-conflicts",lambda root:change(root,"station-audit.json",lambda a:a["duplicate_representations_removed"][0]["conflicting_tags"].clear()),"conflict evidence")
            mutate("unaccounted-raw",lambda root:change(root,"station-audit.json",lambda a:a["duplicate_representations_removed"].clear()),"unaccounted raw")
            with self.assertRaisesRegex(ValueError,"external filtered input"):
                broken=base/"nonfixture"
                shutil.copytree(out,broken)
                change(broken,"manifest.json",lambda m:m.__setitem__("fixture",False))
                validate(broken,allow_prototype=True)
            wrong_input=base/"wrong.pbf"
            wrong_input.write_bytes(source.read_bytes()+b"x")
            with self.assertRaisesRegex(ValueError,"filtered input evidence mismatch"):
                validate(out,allow_prototype=True,allow_fixture=True,filtered_input=wrong_input)
            self.assertEqual(len(manifest["inputEvidence"]["filteredInputSha256"]),64)
            # Exercise explicit baseline without pretending it is real railway data.
            baseline=base/"pinned-legacy-baseline"
            baseline.mkdir()
            (baseline/"manifest.json").write_text(json.dumps({"stations":2}))
            (baseline/"stations.json").write_text(json.dumps([
                {"id":1,"lat":22.11,"lon":77.9,"tags":{"ref":"OLD","network":"Fixture old network"}},
                {"id":99,"lat":22.2,"lon":78.0,"tags":{"ref":"OLD"}}]))
            second=base/"baseline-v2"
            subprocess.run([sys.executable,str(ROOT/"scripts/extract.py"),str(source),
                "--topology-v2","--fixture","--output",str(second),"--baseline",str(baseline),
                "--baseline-commit","a"*40],check=True,cwd=ROOT)
            coverage=json.loads((second/"station-audit.json").read_text())["baselineCoverage"]
            self.assertEqual(coverage["missingRaw"],["99"])
            self.assertEqual(coverage["missingFinal"],["99"])
            self.assertEqual(coverage["addedFinal"],[])
            self.assertEqual(coverage["baseline"]["commit"],"a"*40)
            self.assertEqual(coverage["reviewRequiredIds"],["1"])
            delta=coverage["retainedFinalChanges"][0]
            self.assertEqual(delta["id"],"1")
            self.assertGreater(delta["distanceMetres"],1000)
            self.assertIn("material-coordinate-move",delta["review"])
            self.assertIn("scope-code-or-gauge-change",delta["review"])
            self.assertEqual(delta["tags"]["network"],{"before":"Fixture old network","after":None})
            opts=dict(allow_prototype=True,allow_fixture=True,check_overview=False,
                      filtered_input=source,baseline=baseline,baseline_commit="a"*40)
            validate(second,**opts)
            # Exercise nonfixture validation gates with synthetic bytes only;
            # never publish or treat this test as nationwide acceptance.
            positive=base/"nonfixture-gate"
            shutil.copytree(second,positive)
            change(positive,"manifest.json",lambda m:m.__setitem__("fixture",False))
            external_opts={**opts,"allow_fixture":False}
            validate(positive,**external_opts)
            change(positive,"station-audit.json",lambda a:a["baselineCoverage"]["retainedFinalChanges"].clear())
            with self.assertRaisesRegex(ValueError,"baseline retained station changes"):
                validate(positive,**external_opts)
            # An internally consistent omission of a merged source record
            # must still fail the independent PBF enumeration.
            omitted_source=base/"omitted-source-station"
            shutil.copytree(out,omitted_source)
            def omit_source(a):
                a["rawRecords"]=[row for row in a["rawRecords"] if row["id"]!=7]
                a["raw_station_sources"]["node"]=1
                a["sourceStationCandidates"].pop("7")
                a["duplicate_representations_removed"].clear()
            change(omitted_source,"station-audit.json",omit_source)
            with self.assertRaisesRegex(ValueError,"independent source station enumeration"):
                validate(omitted_source,allow_prototype=True,allow_fixture=True,filtered_input=source)
            with self.assertRaisesRegex(ValueError,"external pinned baseline"):
                validate(second,allow_prototype=True,allow_fixture=True,check_overview=False)
            change(second,"station-audit.json",lambda a:a["baselineCoverage"]["missingRaw"].clear())
            with self.assertRaisesRegex(ValueError,"baseline identity coverage"):
                validate(second,**opts)
            change(second,"station-audit.json",lambda a:a["baselineCoverage"]["missingRaw"].append("99"))
            (baseline/"stations.json").write_text("[]")
            with self.assertRaisesRegex(ValueError,"baseline file evidence mismatch"):
                validate(second,**opts)
            # The prototype refuses to overwrite an existing output or use the live data path.
            for target in (out,ROOT/"data"/"fixture"):
                p=subprocess.run([sys.executable,str(ROOT/"scripts/extract.py"),str(source),
                    "--topology-v2","--fixture","--output",str(target)],cwd=ROOT,capture_output=True)
                self.assertNotEqual(p.returncode,0)
            print(json.dumps({"measurement":"synthetic actual v2 PBF tiles only","rawBytes":raw_bytes,"gzipBytes":gzip_bytes,"runs":len(records),"tileDuplicateCopies":copies}))

    def test_rail_eligibility_and_uncoded_halt(self):
        with tempfile.TemporaryDirectory() as tmp:
            base=pathlib.Path(tmp)
            source, out=base/"policy.osm.pbf", base/"v2"
            # All geometries and IDs are synthetic. Exclusions remain independently auditable.
            ways={
                101:{"railway":"rail","gauge":"1676"},
                102:{"railway":"narrow_gauge"},
                103:{"construction:railway":"rail"},
                104:{"railway":"proposed","proposed":"rail"},
                105:{"disused:railway":"rail"},
                106:{"abandoned:railway":"narrow_gauge"},
                107:{"railway":"rail","disused:railway":"rail"},
                108:{"railway":"platform","construction:railway":"rail"},
                109:{"railway":"rail","construction:railway":"subway"},
                110:{"abandoned:railway":"ferry"},
                111:{"proposed:railway":"tram"},
                112:{"railway":"construction"},
                113:{"disused:railway":"yes"},
                114:{"railway":"rail","proposed:railway":"narrow_gauge"},
                115:{"railway":"construction","construction":"platform"},
                116:{"railway":"rail","service":"yard"},
                117:{"railway":"rail","construction:railway":"mystery"},
                118:{"railway":"station","area":"yes","ref":"AREA"},
                119:{"railway":"odd value","construction:railway":"rail"},
                120:{"railway":"odd  value","proposed:railway":"rail","service":"yard"},
            }
            with osmium.SimpleWriter(str(source)) as writer:
                for nid,location,tags in [(1,(77.1,22.1),{"railway":"halt","name":"Uncoded fixture"}),
                                          (2,(77.2,22.1),{"railway":"station","ref":"GOOD"}),
                                          (3,(77.2,22.2),{})]:
                    writer.add_node(osmium.osm.mutable.Node(id=nid,location=location,tags=tags))
                for wid,tags in ways.items():
                    writer.add_way(osmium.osm.mutable.Way(id=wid,nodes=[1,2,3,1] if wid==118 else [1,2],tags=tags))
            subprocess.run([sys.executable,str(ROOT/"scripts/extract.py"),str(source),
                "--topology-v2","--fixture","--output",str(out)],check=True,cwd=ROOT)
            opts=dict(allow_prototype=True,allow_fixture=True,check_overview=False,filtered_input=source)
            _, metrics=validate(out,**opts)
            m=json.loads((out/"manifest.json").read_text())
            a=json.loads((out/"way-audit.json").read_text())
            self.assertEqual(set(a),{str(i) for i in range(101,108)})
            self.assertEqual(set(m["railEligibility"]["excludedWayIds"]),{str(i) for i in range(108,121)})
            self.assertEqual(m["railEligibility"]["excludedWayIds"],metrics["externalSourceWays"]["excludedWayIds"])
            self.assertEqual(m["railEligibility"]["excludedWayIds"]["110"],"nonrail-lifecycle:lifecycle|abandoned:railway")
            self.assertEqual(m["railEligibility"]["excludedWayIds"]["112"],"unresolved-lifecycle:construction")
            self.assertEqual(m["railEligibility"]["excludedWayIds"]["114"],"conflicting-rail-type:rail|proposed:railway")
            self.assertEqual(m["railEligibility"]["excludedWayIds"]["119"],"nonrail-direct:odd value|construction:railway")
            self.assertEqual(m["railEligibility"]["excludedWayIds"]["120"],"service:yard:odd  value|proposed:railway")
            station=json.loads((out/"station-audit.json").read_text())
            self.assertEqual(station["new_codes"],["AREA","GOOD"])
            self.assertEqual([s["id"] for s in station["missing_codes"]],[1])
            # Internally consistent disappearance of excluded evidence is still detected.
            p=m["railEligibility"]
            reason=p["excludedWayIds"].pop("110")
            p["excludedCategories"][reason]-=1
            if not p["excludedCategories"][reason]:del p["excludedCategories"][reason]
            (out/"manifest.json").write_text(json.dumps(m))
            with self.assertRaisesRegex(ValueError,"independent source exclusion evidence"):
                validate(out,**opts)

    def test_independent_station_fields_and_area_outcomes(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = pathlib.Path(tmp)
            source, out = base/"areas.osm.pbf", base/"v2"
            with osmium.SimpleWriter(str(source)) as writer:
                for nid, lon, lat, tags in [
                    (1,77.0,22.0,{"railway":"station","ref":"NODE","name":"Node fixture","network":"Fixture"}),
                    (2,77.1,22.0,{}),(3,77.1,22.1,{}),(4,77.0,22.1,{}),
                    (5,77.2,22.0,{}),(6,77.3,22.0,{}),(7,77.3,22.1,{}),(8,77.2,22.1,{})
                ]:
                    writer.add_node(osmium.osm.mutable.Node(id=nid,location=(lon,lat),tags=tags))
                for wid, nodes, tags in [
                    (10,[1,2],{"railway":"rail"}),
                    (11,[2,3],{"proposed:railway":"rail"}),
                    (12,[3,4],{"railway":"construction","service":"spur"}),
                    (20,[1,2,3,4,1],{"railway":"station","area":"yes","ref":"AREA"}),
                    (21,[5,6,7,8,5],{}),
                    (22,[2,3],{"railway":"halt","ref":"UNRESOLVED"})
                ]:
                    writer.add_way(osmium.osm.mutable.Way(id=wid,nodes=nodes,tags=tags))
                writer.add_relation(osmium.osm.mutable.Relation(id=30,
                    members=[("w",21,"outer")],
                    tags={"type":"multipolygon","railway":"station","ref":"REL","name":"Relation fixture"}))
            subprocess.run([sys.executable,str(ROOT/"scripts/extract.py"),str(source),
                "--topology-v2","--fixture","--output",str(out)],check=True,cwd=ROOT)
            opts = dict(allow_prototype=True,allow_fixture=True,check_overview=False,
                        filtered_input=source)
            _, metrics = validate(out, **opts)
            audit = json.loads((out/"station-audit.json").read_text())
            self.assertEqual(audit["sourceStationCandidates"],
                {"1":"node","osm-way-20":"way","osm-way-22":"way","osm-relation-30":"relation"})
            self.assertEqual(audit["rejectedStationIds"],{"osm-way-22":"no-emitted-area"})
            self.assertEqual(metrics["unresolvedStationAreas"],["osm-way-22"])
            self.assertEqual(metrics["externalSourceWays"]["includedCategories"],
                             {"rail":1,"lifecycle|proposed:railway":1})
            self.assertEqual(metrics["externalSourceWays"]["excludedCategories"],
                             {"service:spur:construction":1,"station-area:station":1,
                              "station-area:halt":1,"outside-policy:untagged":1})
            self.assertEqual({str(s["id"]) for s in audit["rawRecords"]},
                             {"1","osm-way-20","osm-relation-30"})

            def attack(name, edit, message):
                root=base/name
                shutil.copytree(out,root)
                a=json.loads((root/"station-audit.json").read_text())
                rows=json.loads((root/"stations.json").read_text())
                m=json.loads((root/"manifest.json").read_text())
                edit(a,rows,m)
                for filename,obj in [("station-audit.json",a),("stations.json",rows),("manifest.json",m)]:
                    (root/filename).write_text(json.dumps(obj))
                # The altered evidence is internally consistent; external input must reject it.
                validate(root,allow_prototype=True,allow_fixture=True,check_overview=False)
                with self.assertRaisesRegex(ValueError,message):
                    validate(root,**opts)

            def fabricate_rejection(a,rows,m,key,kind,reason):
                a["rawRecords"]=[s for s in a["rawRecords"] if str(s["id"])!=key]
                rows[:]=[s for s in rows if str(s["id"])!=key]
                del a["raw_station_sources"][kind]
                a["rejectedStationIds"][key]=reason
                a["final_records"]=m["stations"]=len(rows)

            attack("false-node-rejection",lambda a,s,m:fabricate_rejection(
                a,s,m,"1","node","invalid-node-location"),"independent source station rejection")
            attack("false-area-rejection",lambda a,s,m:fabricate_rejection(
                a,s,m,"osm-relation-30","relation","no-emitted-area"),"independent source station rejection")

            def alter_fields(a,rows,m,key):
                for seq in (a["rawRecords"],rows):
                    row=next(s for s in seq if str(s["id"])==key)
                    row["lat"]+=0.01
                    row["tags"]["network"]="Fabricated network"

            attack("changed-node",lambda a,s,m:alter_fields(a,s,m,"1"),
                   "independent source station fields")
            attack("changed-area",lambda a,s,m:alter_fields(a,s,m,"osm-way-20"),
                   "independent source station fields")


if __name__=="__main__":
    unittest.main()
