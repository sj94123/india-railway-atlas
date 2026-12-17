"""Metadata-only review. No PBF GET, no retry, no self-approval.
Run under a separately approved outer timeout, never self-approve this pin.
"""
import json
import re
import urllib.request

BASE='https://download.geofabrik.de/asia/india/'
NAME='india-261215.osm.pbf'
CAP=2**31
EXPECTED_MD5='f3ccb8e6682aa976afc92f272b285ee3'  # owner text, issue #1 comment 7792453060

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise ValueError('redirect refused')

def collect(opener=None):
    opener=opener or urllib.request.build_opener(NoRedirect())
    with opener.open(urllib.request.Request(BASE+NAME+'.md5',method='GET'),timeout=15) as res:
        if res.status!=200 or res.geturl()!=BASE+NAME+'.md5':
            raise ValueError('unexpected checksum response')
        lengths=res.headers.get_all('Content-Length') or []
        if len(lengths)!=1 or not re.fullmatch(r'[0-9]+',lengths[0]) or not 0<int(lengths[0])<=128:
            raise ValueError('invalid checksum content length')
        raw=res.read(int(lengths[0]))
        if len(raw)!=int(lengths[0]):
            raise ValueError('truncated checksum')
    if len(raw)>128:
        raise ValueError('checksum size cap exceeded')
    m=re.fullmatch(rb'([0-9a-f]{32}) [ *]'+re.escape(NAME.encode())+rb'\r?\n?',raw)
    if not m:
        raise ValueError('invalid named checksum')
    if m.group(1).decode()!=EXPECTED_MD5:
        raise ValueError('provider checksum differs from owner pin')
    with opener.open(urllib.request.Request(BASE+NAME,method='HEAD'),timeout=15) as res:
        if res.status!=200 or res.geturl()!=BASE+NAME:
            raise ValueError('unexpected HEAD response')
        sizes=res.headers.get_all('Content-Length') or []
        if len(sizes)!=1 or not re.fullmatch(r'[0-9]+',sizes[0]):
            raise ValueError('missing/ambiguous size')
        size=int(sizes[0])
    if not 0<size<=CAP:
        raise ValueError('source size cap exceeded')
    return {'schema':'india-source-metadata-83-v1','name':NAME,
            'checksumUrl':BASE+NAME+'.md5','checksumStatus':200,
            'headUrl':BASE+NAME,'headStatus':200,
            'ownerMd5':EXPECTED_MD5,'providerMd5':m.group(1).decode(),'bytes':size,
            'status':'metadata-only-pending-independent-review'}

if __name__=='__main__':
    print('SOURCE_METADATA_83 '+json.dumps(collect(),sort_keys=True),flush=True)
