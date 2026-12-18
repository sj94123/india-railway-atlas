"""Offline only: mock transport; never make a network request."""
import importlib.util
import pathlib
import unittest
import contextlib
import io
import json
import runpy
from unittest.mock import patch

path = pathlib.Path(__file__).resolve().parents[1] / "tools" / "regional_metadata_90.py"
spec = importlib.util.spec_from_file_location("regional_metadata_90", path)
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)

DIGEST = b"a" * 32
BODY = DIGEST + b"  " + m.NAME.encode() + b"\n"

class Response:
    def __init__(self, n, data=b"", status=200, extra=()):
        self.headers = [("Content-Length", str(n)), *extra]
        self.data, self.status, self.reads, self.closed = data, status, [], False
    def getheaders(self):
        return self.headers
    def read(self, n):
        self.reads.append(n)
        out, self.data = self.data[:n], self.data[n:]
        return out
    def close(self):
        self.closed = True

class Transport:
    def __init__(self, *responses):
        self.responses, self.calls, self.closed = list(responses), [], 0
    def __call__(self, host, timeout):
        assert host == m.HOST and timeout == 12
        return self
    def request(self, method, path, headers):
        self.calls.append((method, path, headers))
    def getresponse(self):
        return self.responses.pop(0)
    def close(self):
        self.closed += 1

class MetadataTests(unittest.TestCase):
    def test_exact_requests_no_pbf_read(self):
        head, checksum = Response(m.PBF_CAP), Response(len(BODY), BODY)
        t = Transport(head, checksum)
        report = m.collect(t)
        self.assertEqual([(a,b) for a,b,_ in t.calls],
                         [("HEAD",m.PATH),("GET",m.PATH+".md5")])
        self.assertEqual(head.reads, [])
        self.assertEqual(checksum.reads, [len(BODY),1])
        self.assertTrue(head.closed and checksum.closed)
        self.assertEqual(t.closed,2)
        self.assertEqual(report["expectedBytesProvisional"],m.PBF_CAP)
        self.assertEqual(report["providerMd5Provisional"],DIGEST.decode())
        self.assertFalse(report["bulkAuthorized"])
        self.assertEqual(report["pbfBodyBytesRead"],0)
        self.assertTrue(all(h["Accept-Encoding"]=="identity" for _,_,h in t.calls))
    def test_bad_head_aborts_before_checksum(self):
        for r in (Response(0), Response(m.PBF_CAP+1), Response(1,status=302),
                  Response(1,status=429), Response(1,extra=[("Content-Length","1")]),
                  Response(1,extra=[("Transfer-Encoding","chunked")]),
                  Response(1,extra=[("Content-Encoding","gzip")]),
                  Response(1,extra=[("Content-Encoding","identity"),("Content-Encoding","identity")]),
                  Response(1,extra=[("Content-Range","bytes 0-0/1")])):
            with self.subTest(headers=r.headers,status=r.status):
                t=Transport(r)
                with self.assertRaises(ValueError): m.collect(t)
                self.assertEqual(len(t.calls),1)
                self.assertEqual(r.reads,[])
                self.assertTrue(r.closed)
                self.assertEqual(t.closed,1)
    def test_bad_checksum(self):
        for r in (Response(m.MD5_CAP+1), Response(len(BODY)+1,BODY),
                  Response(len(BODY)-1,BODY), Response(4,b"oops"),
                  Response(len(BODY),BODY,status=206),
                  Response(len(BODY),BODY,extra=[("Content-Encoding","gzip")]),
                  Response(len(BODY),BODY,extra=[("Content-Length",str(len(BODY)))])):
            with self.subTest(headers=r.headers,status=r.status):
                t=Transport(Response(1),r)
                with self.assertRaises(ValueError): m.collect(t)
                self.assertEqual(len(t.calls),2)
                self.assertTrue(r.closed)
                self.assertEqual(t.closed,2)
    def test_missing_or_invalid_length(self):
        for headers in ([],[("Content-Length","+1")],[("Content-Length","1,1")],
                        [("Content-Length","9"*11)]):
            r=Response(1); r.headers=headers
            with self.assertRaises(ValueError): m.collect(Transport(r))
    def test_wrong_filename_and_nonhex(self):
        for b in (DIGEST+b"  india-261215.osm.pbf\n",
                  b"z"*32+b"  "+m.NAME.encode()+b"\n"):
            with self.assertRaises(ValueError):
                m.collect(Transport(Response(1),Response(len(b),b)))
    def test_forbidden_get_pbf(self):
        t=Transport()
        with self.assertRaises(ValueError): m.request("GET",m.PATH,m.PBF_CAP,t)
        self.assertEqual(t.calls,[])
    def test_entry_point_stage_and_status(self):
        # Run the real __main__ guard with only an injected offline transport.
        for responses, stage, reason, status, calls in (
            ([Response(1,status=404)], "pbf_head", "http_status", 404, 1),
            ([Response(1),Response(1,status=404)], "checksum_get", "http_status", 404, 2),
            ([Response(1),Response(4,b"oops")], "checksum_parse", "named_checksum", None, 2),
        ):
            with self.subTest(stage=stage):
                transport = Transport(*responses)
                output = io.StringIO()
                with patch("http.client.HTTPSConnection", transport), contextlib.redirect_stdout(output):
                    with self.assertRaises(SystemExit) as exit:
                        runpy.run_path(str(path), run_name="__main__")
                self.assertEqual(exit.exception.code, 1)
                lines = output.getvalue().splitlines()
                self.assertEqual(lines[0], "REGIONAL_METADATA_92 entry; bulk disabled")
                self.assertEqual(len(lines), 2)
                expected = {"stage":stage, "reason":reason, "bulkAuthorized":False}
                if status is not None:
                    expected["httpStatus"] = status
                self.assertEqual(json.loads(lines[1].removeprefix("REGIONAL_METADATA_92 failure ")), expected)
                self.assertEqual(len(transport.calls), calls)
                self.assertEqual(responses[0].reads, [])

    def test_transport_exception_is_sanitized(self):
        def bad_factory(*args, **kwargs):
            raise OSError("private remote diagnostic token")
        output = io.StringIO()
        with patch("http.client.HTTPSConnection", bad_factory), contextlib.redirect_stdout(output):
            self.assertEqual(m.main(),1)
        self.assertNotIn("private remote", output.getvalue())
        self.assertEqual(json.loads(output.getvalue().splitlines()[1].removeprefix("REGIONAL_METADATA_92 failure ")),
                         {"stage":"pbf_head","reason":"network","bulkAuthorized":False})

if __name__ == "__main__":
    unittest.main()
