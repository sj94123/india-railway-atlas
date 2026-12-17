import hashlib
import io
import pathlib
import sys
import tempfile
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "tools"))
import pinned_stage_download as d

class Response(io.BytesIO):
    status = 200
    def __init__(self, body=b"abc", **changes):
        super().__init__(body)
        self.fields = {"content-length":"3","content-type":"application/octet-stream", **changes}
    def getheaders(self):
        return list(self.fields.items())

class Download(unittest.TestCase):
    def test_exact_pin(self):
        self.assertEqual((d.HOST,d.BASE,d.NAME,d.SIZE,d.MD5), ("download.geofabrik.de","/asia/india/","india-261215.osm.pbf",1723878705,"f3ccb8e6682aa976afc92f272b285ee3"))
    def test_protocol_and_bytes(self):
        r=Response()
        self.assertEqual(d.headers(r,3,d.PBF_TYPES,3),3)
        out=io.BytesIO()
        self.assertEqual(d.stream(r,out,3),hashlib.md5(b"abc").hexdigest())
        self.assertEqual(out.getvalue(),b"abc")
        for payload in (b"ab",b"abcd"):
            with self.assertRaises(ValueError):
                d.stream(Response(payload),io.BytesIO(),3)
    def test_reject_headers(self):
        for status in (206,301,302,404):
            r=Response();r.status=status
            with self.assertRaises(ValueError): d.headers(r,3,d.PBF_TYPES,3)
        for changes in ({"content-type":"text/html"},{"content-encoding":"gzip"},{"content-range":"bytes 0-2/3"},{"transfer-encoding":"chunked"},{"content-length":"4"},{"content-length":"2"},{"Content-Length":"3"}):
            with self.assertRaises(ValueError): d.headers(Response(**changes),3,d.PBF_TYPES,3)
    def test_checksum_precedes_bulk_and_cleanup(self):
        for good in (False,True):
            with tempfile.TemporaryDirectory() as tmp:
                root=pathlib.Path(tmp);calls=[]
                def fetch(path,target,*args):
                    calls.append(path)
                    if path.endswith(".md5"):
                        target.write_text((d.MD5 if good else "0"*32)+"  "+d.NAME+"\n")
                    else:
                        target.write_bytes(b"bad")
                    return "0"*32
                with self.assertRaises(ValueError): d.download(root,fetch)
                self.assertEqual(len(calls),2 if good else 1)
                self.assertEqual(list(root.iterdir()),[])
    def test_fresh_paths(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=pathlib.Path(tmp); p=root/d.NAME;p.write_bytes(b"preserve")
            with self.assertRaises(ValueError): d.download(root,lambda *a: self.fail("network"))
            self.assertEqual(p.read_bytes(),b"preserve")

if __name__=="__main__":
    unittest.main()
