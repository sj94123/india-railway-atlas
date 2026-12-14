import copy
import json
from pathlib import Path
import stat
import tempfile
import unittest
import warnings
import zipfile

from release_gate import (ROOT_FILES, digest, unpack, check_transform, check_report,
                          check_provenance, check_ref_lease, CANDIDATE, REPO, BRANCH, WORKFLOW,
                          check_fresh_report, FRESH_PAIRS, EVIDENCE_FILES, unpack_evidence)


class GateTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def archive(self, extra=None):
        path = self.root / 'a.zip'
        with zipfile.ZipFile(path, 'w', compression=zipfile.ZIP_DEFLATED) as z:
            for name in sorted(ROOT_FILES | {'snapshot/manifest.json'}):
                z.writestr(name, '{}')
            if extra:
                z.writestr(*extra)
        return path

    def test_zip(self):
        p = self.archive()
        unpack(p, self.root / 'out', digest(p))
        self.assertEqual((self.root / 'out/snapshot/manifest.json').read_text(), '{}')
        with self.assertRaises(ValueError):
            unpack(p, self.root / 'other', '0'*64)

    def test_bad_zip_entries(self):
        link = zipfile.ZipInfo('snapshot/20_75.json')
        link.create_system = 3
        link.external_attr = (stat.S_IFLNK | 0o777) << 16
        with warnings.catch_warnings():
            warnings.simplefilter('ignore', UserWarning)
            for name in ('../escape', '/abs', 'snapshot\\manifest.json', 'provider.md5', link):
                with self.subTest(name=name), self.assertRaises(ValueError):
                    p = self.archive((name, 'x'))
                    unpack(p, self.root / 'out', digest(p))
        self.assertFalse((self.root / 'out').exists())

    def test_expansion_cap(self):
        p = self.archive(('snapshot/20_75.json', 'x'*100000))
        with self.assertRaises(ValueError):
            unpack(p, self.root / 'out', digest(p), cap=4096)

    def test_compact_archive(self):
        p = self.root / 'compact.zip'
        def make(extra=None):
            with zipfile.ZipFile(p, 'w', compression=zipfile.ZIP_DEFLATED) as z:
                for name in sorted(EVIDENCE_FILES):
                    z.writestr(name, '{}')
                if extra:
                    z.writestr(*extra)
        make()
        unpack_evidence(p, self.root/'compact', digest(p), 4096)
        self.assertEqual({x.name for x in (self.root/'compact').iterdir()}, EVIDENCE_FILES)
        for extra in (('../escape','x'), ('source-review.json','x')):
            with warnings.catch_warnings():
                warnings.simplefilter('ignore', UserWarning)
                make(extra)
            with self.assertRaises(ValueError):
                unpack_evidence(p, self.root/'bad', digest(p), 4096)
        make()
        with self.assertRaises(ValueError):
            unpack_evidence(p, self.root/'bad', digest(p), 1)
        with self.assertRaises(ValueError):
            unpack_evidence(p, self.root/'bad', '0'*64, 4096)

    def test_transform(self):
        a, b = self.root/'a', self.root/'b'
        a.mkdir(); b.mkdir()
        m = {'prototype':True,'fixture':False,'topologySchemaVersion':2,'stations':1}
        for directory in (a,b):
            (directory/'stations.json').write_text('[]')
        (a/'manifest.json').write_text(json.dumps(m))
        m['prototype'] = False
        (b/'manifest.json').write_text(json.dumps(m))
        binding = {'files':{'snapshot/'+p.name:{'sha256':digest(p)} for p in a.iterdir()}}
        check_transform(a,b,binding,digest(b/'manifest.json'))
        m['stations'] = 2
        (b/'manifest.json').write_text(json.dumps(m))
        with self.assertRaises(ValueError):
            check_transform(a,b,binding,digest(b/'manifest.json'))
        m['stations'] = 1
        (b/'manifest.json').write_text(json.dumps(m))
        (b/'stations.json').write_text('[1]')
        with self.assertRaises(ValueError):
            check_transform(a,b,binding,digest(b/'manifest.json'))

    def test_provenance(self):
        r = dict(id=1,workflow_id=WORKFLOW,head_sha=CANDIDATE,head_branch=BRANCH,event='workflow_dispatch',
                 status='completed',conclusion='success',repository={'full_name':REPO},
                 head_repository={'full_name':REPO},run_attempt=2)
        j = dict(name='stage',run_id=1,run_attempt=2,head_sha=CANDIDATE,status='completed',conclusion='success')
        a = dict(id=3,name='railway-v2-staged-not-accepted',expired=False,workflow_run={'id':1,'head_sha':CANDIDATE},
                 digest='sha256:'+'a'*64,size_in_bytes=123)
        args = dict(run_id=1,artifact_id=3,archive_sha='a'*64)
        check_provenance(r,[j],a,**args)
        for obj,key,value in ((r,'head_sha','wrong'),(r,'conclusion','failure'),(j,'run_attempt',1),
                              (j,'conclusion','skipped'),(a,'id',4),(a,'expired',True),(a,'digest','bad')):
            old=obj[key]; obj[key]=value
            with self.subTest(key=key), self.assertRaises(ValueError):
                check_provenance(r,[j],a,**args)
            obj[key]=old

    def test_lease(self):
        refs = {'refs/heads/main':'a'*40,'refs/heads/'+BRANCH:CANDIDATE}
        check_ref_lease(refs,'a'*40)
        with self.assertRaises(ValueError):
            check_ref_lease(refs,'b'*40)
        refs['refs/heads/'+BRANCH] = 'b'*40
        with self.assertRaises(ValueError):
            check_ref_lease(refs,'a'*40)

    def test_fresh_report(self):
        binding = {'source': {'sha256': 'c'}}
        reviewed = dict(candidateCommit=CANDIDATE,bindingSha256='a',engineSha256='b',
                        stationDenominator=4,coverage=dict(resolved=2,unresolved=1,noClaim=1,networkBlocked=0),
                        automaticDirectionalSuccesses=2)
        raw = dict(reviewed,status='review-required-not-accepted',source=binding['source'],pairs=[])
        for a,b,x,y in FRESH_PAIRS:
            raw['pairs'].append(dict(a=a,b=b,stationIds=[x,y],automatic=[
                {'status':'attachment-unresolved'}, {'status':'attachment-unresolved'}]))
        raw['pairs'][0]['automatic'] = [dict(status='ok',km=38.8,loaded=8,pointCount=10)]*2
        self.assertEqual(check_fresh_report(raw,reviewed,binding),2)
        for mutate in (
                lambda r: r['pairs'].pop(),
                lambda r: r['pairs'][1].update(stationIds=['wrong','wrong']),
                lambda r: r['pairs'][0]['automatic'].pop(),
                lambda r: r['pairs'][0]['automatic'][0].update(km=float('inf')),
                lambda r: r['pairs'][0]['automatic'][0].update(loaded=49),
                lambda r: r['pairs'][0]['automatic'][0].update(status='attachment-unresolved'),
                lambda r: r.update(automaticDirectionalSuccesses=4),
                lambda r: r.update(stationDenominator=5),
                lambda r: r.update(candidateCommit='old')):
            bad=copy.deepcopy(raw); mutate(bad)
            with self.assertRaises(ValueError):
                check_fresh_report(bad,reviewed,binding)

    def test_report(self):
        p = dict(schemaVersion=1,candidateCommit=CANDIDATE,minimumResolved=2,minimumAutomaticDirectionalSuccesses=1,
                 routeOracle=['route'],sectionOracle=['section'],trackLifecycleOracle=['track'],
                 uiOracle=['search-select-positive','search-select-unresolved'])
        r = dict(schemaVersion=1,candidateCommit=CANDIDATE,bindingSha256='a',engineSha256='b',sourceSha256='c',
                 stationDenominator=4,coverage=dict(resolved=2,unresolved=1,noClaim=1,networkBlocked=0),
                 automaticDirectionalSuccesses=1)
        for key in ('routeOracle','sectionOracle','trackLifecycleOracle','uiOracle'):
            r[key]={i:'pass' for i in p[key]}
        args = (p,{'source':{'sha256':'c'}},'a','b')
        check_report(r,*args)
        for changes in ({'coverage':dict(resolved=0,unresolved=3,noClaim=1,networkBlocked=0)},
                        {'automaticDirectionalSuccesses':0},{'uiOracle':{'search-select-positive':'pass'}},
                        {'stationDenominator':5},{'sourceSha256':'wrong'}):
            bad=copy.deepcopy(r); bad.update(changes)
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                check_report(bad,*args)


if __name__ == '__main__':
    unittest.main()
