"""Offline metadata protocol controls. No actual network."""
import io
import sys
import unittest
from email.message import Message
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
import source_metadata_83 as m

class Response(io.BytesIO):
    def __init__(self,url,body=b'',lengths=(),status=200):
        super().__init__(body)
        self.url=url
        self.status=status
        self.headers=Message()
        for size in lengths:
            self.headers.add_header('Content-Length',str(size))
    def geturl(self):
        return self.url

class Opener:
    def __init__(self,responses):
        self.responses=iter(responses)
        self.calls=[]
    def open(self,req,timeout):
        self.calls.append((req.get_method(),req.full_url,timeout))
        return next(self.responses)

class MetadataTest(unittest.TestCase):
    def run_case(self,body=None,checksum_lengths=None,head_lengths=('1722412644',),head_status=200,checksum_url=None):
        if body is None:
            body=(m.EXPECTED_MD5+'  '+m.NAME+'\n').encode()
        if checksum_lengths is None:
            checksum_lengths=(str(len(body)),)
        op=Opener([Response(checksum_url or m.BASE+m.NAME+'.md5',body,checksum_lengths),
                   Response(m.BASE+m.NAME,lengths=head_lengths,status=head_status)])
        return op
    def test_positive_exact_protocol(self):
        op=self.run_case()
        report=m.collect(op)
        self.assertEqual(report['providerMd5'],m.EXPECTED_MD5)
        self.assertEqual(report['bytes'],1722412644) # synthetic fixture, not actual pin
        self.assertEqual(report['status'],'metadata-only-pending-independent-review')
        self.assertEqual(op.calls,[('GET',m.BASE+m.NAME+'.md5',15),('HEAD',m.BASE+m.NAME,15)])
    def test_bad_checksums_stop_before_head(self):
        for op in (self.run_case(body=b'0'*32+b'  '+m.NAME.encode()+b'\n'),
                   self.run_case(body=b'x'*129),self.run_case(checksum_lengths=('55','55')),
                   self.run_case(checksum_lengths=()),self.run_case(checksum_lengths=('56',)),
                   self.run_case(checksum_url='https://example.org/')):
            with self.subTest(op=op),self.assertRaises(ValueError):
                m.collect(op)
            self.assertEqual(len(op.calls),1)
    def test_invalid_head_never_gets_body(self):
        for op in (self.run_case(head_lengths=()),self.run_case(head_lengths=('1','2')),
                   self.run_case(head_lengths=('0',)),self.run_case(head_lengths=(str(m.CAP+1),)),
                   self.run_case(head_status=206)):
            with self.subTest(op=op),self.assertRaises(ValueError):
                m.collect(op)
            self.assertEqual([x[0] for x in op.calls],['GET','HEAD'])
    def test_redirect_refused(self):
        with self.assertRaises(ValueError):
            m.NoRedirect().redirect_request(None,None,302,'',{},'https://example.org/')

if __name__=='__main__':
    unittest.main()
