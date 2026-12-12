import json
import pathlib
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]/"tools"))
from railway_coverage import compare, load, pinned_files, metres


def write(path,obj):
    path.write_text(json.dumps(obj))


def way(wid, coords, tags=None, run=None):
    row={"id":wid,"type":"way","tags":tags or {"railway":"rail"},
         "geometry":[{"lat":lat,"lon":lon} for lat,lon in coords]}
    if run is not None:
        row["run"]=run
        for i,p in enumerate(row["geometry"]):
            p.update(nodeId=str(100+i+run),vertexIndex=run+i)
    return row


class Coverage(unittest.TestCase):
    def test_pinned_baseline_and_candidate(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo=pathlib.Path(tmp)
            old=repo/"data"; old.mkdir()
            new=repo/"candidate"; new.mkdir()
            def git(*args):
                return subprocess.check_output(["git","-C",tmp,*args]).decode().strip()
            git("init","-q")
            coords=[(20.9,75),(21.1,75),(21.2,75)]
            a=way(1,coords)
            b=way(2,[(20.1,75),(20.2,75)])
            c=way(4,[(20.3,75),(20.4,75)])
            d=way(5,[(20.7,75),(20.8,75)],{"railway":"rail","tracks":"1","usage":"main"})
            write(old/"manifest.json",{"cells":["20_75","21_75"]})
            write(old/"20_75.json",[a,b,c,d]); write(old/"21_75.json",[a])
            git("add","data")
            git("-c","user.name=Test","-c","user.email=test@example.invalid","commit","-qm","baseline")
            commit=git("rev-parse","HEAD")
            pinned=pinned_files(repo,commit)
            ways,totals,hashes=load(old,pinned=pinned)
            self.assertEqual(set(ways),{1,2,4,5})
            self.assertEqual(len(hashes),3)
            self.assertAlmostEqual(sum(totals.values()),sum(metres(x,y) for x,y in zip(coords,coords[1:]))+
                                   metres((20.1,75),(20.2,75))+metres((20.3,75),(20.4,75))+metres((20.7,75),(20.8,75)))
            x=way(1,coords[:2],run=0)
            y=way(3,[(20.5,75),(20.6,75)],{"railway":"rail","service":"crossover"},run=0)
            write(new/"manifest.json",{"cells":["20_75","21_75"],"topologySchemaVersion":2})
            z=way(5,[(20.7,75),(20.8,75)],{"railway":"rail","tracks":"2;3","usage":"branch"},run=0)
            write(new/"20_75.json",[x,y,z]);write(new/"21_75.json",[x])
            write(new/"way-audit.json",{"1":{"runs":[[0,2]]},"3":{"runs":[[0,2]]},"4":{"runs":[]},"5":{"runs":[[0,2]]}})
            result=compare(old,new,repo=repo,commit=commit)
            self.assertEqual([(v["id"],v["review"]) for v in result["missing"]],
                             [(2,"unexplained-absence"),(4,"candidate-zero-run")])
            self.assertEqual(result["added"][0]["possiblePolicyExplanations"],["crossover-retained-in-v2"])
            self.assertEqual([v["id"] for v in result["changed"]],[1,5])
            transition=result["changed"][1]
            self.assertIn("tracks=1",transition["beforeClass"])
            self.assertIn("tracks=2;3",transition["afterClass"])
            self.assertIn("usage=branch",transition["afterClass"])
            self.assertEqual(transition["beforeMetres"],transition["afterMetres"])
            self.assertLess(result["changed"][0]["afterMetres"],result["changed"][0]["beforeMetres"])
            # A conflicting duplicate is not silently accepted.
            write(new/"21_75.json",[way(1,coords,run=0)])
            with self.assertRaisesRegex(ValueError,"conflicting cross-tile"):
                compare(old,new,repo=repo,commit=commit)
            # Even innocuous whitespace changes invalidate pinned bytes.
            with (old/"20_75.json").open("a") as f:f.write(" ")
            with self.assertRaisesRegex(ValueError,"Git blob mismatch"):
                load(old,pinned=pinned)


if __name__=="__main__":
    unittest.main()
