"""Actual pyosmium PBF -> isolated v2 extractor smoke test, never writes data/."""
import gzip
import json
import pathlib
import subprocess
import sys
import tempfile
import unittest
import osmium

ROOT=pathlib.Path(__file__).resolve().parents[1]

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
            self.assertEqual(len(audit["duplicate_representations_removed"]),1)
            merge=audit["duplicate_representations_removed"][0]
            self.assertEqual(merge["kept_raw"]["tags"]["name"],"Fixture A")
            self.assertEqual(merge["removed_raw"]["tags"]["name"],"Fixture B")
            self.assertEqual(merge["conflicting_tags"]["name"],{"kept":"Fixture A","removed":"Fixture B"})
            # The prototype refuses to overwrite an existing output or use the live data path.
            for target in (out,ROOT/"data"/"fixture"):
                p=subprocess.run([sys.executable,str(ROOT/"scripts/extract.py"),str(source),
                    "--topology-v2","--fixture","--output",str(target)],cwd=ROOT,capture_output=True)
                self.assertNotEqual(p.returncode,0)
            print(json.dumps({"measurement":"synthetic actual v2 PBF tiles only","rawBytes":raw_bytes,"gzipBytes":gzip_bytes,"runs":len(records),"tileDuplicateCopies":copies}))

if __name__=="__main__":
    unittest.main()
