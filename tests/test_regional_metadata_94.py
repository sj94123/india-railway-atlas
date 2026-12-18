"""Offline transport controls, including independent endpoint outcomes."""
import contextlib
import io
import pathlib
import sys
import unittest
import urllib.error
from unittest.mock import patch

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "tools"))
import regional_metadata_94 as m
from test_regional_metadata_90 import Response, BODY


class Opener:
    def __init__(self, *responses):
        self.responses = list(responses)
        self.calls = []

    def open(self, req, timeout):
        self.calls.append((req.get_method(), req.full_url))
        assert timeout == 12 and req.get_header("Accept-encoding") == "identity"
        res = self.responses.pop(0)
        if isinstance(res, Exception):
            raise res
        if not hasattr(res, "geturl"):
            res.geturl = lambda: req.full_url
        return res


class AlternativeTests(unittest.TestCase):
    def check_calls(self, opener):
        self.assertEqual(opener.calls, [("GET", m.BASE+m.PATH+".md5"),
                                        ("HEAD", m.BASE+m.PATH)])

    def test_success_and_no_head_body(self):
        side, head = Response(len(BODY), BODY), Response(m.PBF_CAP)
        opener = Opener(side, head)
        result = m.collect(opener)
        self.check_calls(opener)
        self.assertTrue(result["headOutcome"]["ok"] and result["checksumOutcome"]["ok"])
        self.assertFalse(result["bulkAuthorized"])
        self.assertEqual(result["pbfBodyBytesRead"], 0)
        self.assertEqual(side.reads, [len(BODY), 1])
        self.assertEqual(head.reads, [])
        self.assertTrue(side.closed and head.closed)

    def test_independent_failures(self):
        for side, head, a, b in (
            (OSError("secret"), Response(1), False, True),
            (Response(len(BODY), BODY), OSError("secret"), True, False),
            (Response(4,b"oops"), Response(1,status=404), False, False),
            (Response(len(BODY), BODY), Response(1,extra=[("Transfer-Encoding","chunked")]), True, False),
        ):
            opener = Opener(side, head)
            result = m.collect(opener)
            self.check_calls(opener)
            self.assertEqual((result["checksumOutcome"]["ok"], result["headOutcome"]["ok"]), (a,b))
            self.assertEqual(result["status"], "metadata-only-incomplete")
            self.assertFalse(result["bulkAuthorized"])
            self.assertNotIn("secret", str(result))

    def test_scope_redirect_and_proxy(self):
        opener = Opener()
        with self.assertRaises(ValueError):
            m.request("GET",m.PATH,m.PBF_CAP,opener)
        self.assertEqual(opener.calls, [])
        redirect_body = io.BytesIO(b"do not read")
        with self.assertRaises(m.DiagnosticFailure):
            m.NoRedirect().redirect_request(None,redirect_body,302,None,None,"https://other.invalid/")
        self.assertTrue(redirect_body.closed)
        self.assertEqual(m.proxy_policy({}), {})
        self.assertEqual(m.proxy_policy({"https":"http://proxy.invalid:8080","http":"ignored"}),
                         {"https":"http://proxy.invalid:8080"})
        for v in ("http://user:pass@proxy.invalid","https://proxy.invalid",
                  "http://proxy.invalid/path","http://proxy.invalid:0"):
            with self.assertRaises(ValueError):
                m.proxy_policy({"https":v})

    def test_http_error_and_unexpected_url(self):
        head = Response(1)
        head.geturl = lambda: "https://other.invalid/"
        err = urllib.error.HTTPError(m.BASE+m.PATH+".md5",404,"secret",{},None)
        opener = Opener(err,head)
        result = m.collect(opener)
        self.check_calls(opener)
        self.assertEqual(result["checksumOutcome"]["httpStatus"],404)
        self.assertEqual(result["headOutcome"]["reason"],"request_scope")
        self.assertEqual(head.reads,[])
        self.assertTrue(head.closed)

    def test_entry_failure_is_sanitized_and_nonzero(self):
        opener = Opener(urllib.error.URLError(OSError("secret")), Response(1))
        output = io.StringIO()
        with patch.object(m,"make_opener",return_value=opener), contextlib.redirect_stdout(output):
            self.assertEqual(m.main(),1)
        self.check_calls(opener)
        self.assertNotIn("secret",output.getvalue())
        self.assertIn('"bulkAuthorized":false',output.getvalue())


if __name__ == "__main__":
    unittest.main()
