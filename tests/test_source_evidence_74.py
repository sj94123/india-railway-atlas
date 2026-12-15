import hashlib
import pathlib
import tempfile
import unittest
from source_evidence_74 import collect, verify_source, NAME, reader, TARGETS, CANDIDATES, NEAR_WAYS


def obj(kind, ident, **kw):
    return dict(type=kind,id=ident,version=1,tags={},**kw)


def fixture():
    n = [obj('n',i,location=[0,0]) for i in (1,2,3,4,5,6)]
    w = [obj('w',1,nodes=[2,3]),obj('w',10,nodes=[1,2]),obj('w',11,nodes=[4,5]),obj('w',12,nodes=[2,6])]
    w[1]['tags']={'railway':'rail','gauge':'1676'}
    w[2]['tags']={'railway':'rail','bridge':'yes','layer':'1'}
    w[3]['tags']={'railway':'rail','service':'yard','abandoned':'yes'}
    r = [obj('r',1,members=[dict(type='n',id=1,role='station'),dict(type='n',id=2,role='stop'),dict(type='n',id=2,role='platform'),dict(type='n',id=3,role='stop')]),
         obj('r',2,members=[dict(type='w',id=1,role=''),dict(type='n',id=4,role='stop')])]
    r[0]['tags']={'public_transport':'stop_area'}; r[1]['tags']={'route':'train'}
    return {'n':n,'w':w,'r':r}


def scanner(data):
    def scan(kind, ids, incident, relation_tag):
        for row in data[kind]:
            if row['id'] in ids or kind=='w' and incident.intersection(row['nodes']) or kind=='r' and (
                relation_tag=='area' and row['tags'].get('public_transport')=='stop_area' or
                relation_tag=='train' and row['tags'].get('route')=='train'):
                yield row
    return scan


class Tests(unittest.TestCase):
    def test_typed_collision_duplicate_members_route_only(self):
        x=collect(scanner(fixture()),{'A':'n1','B':'w1'},set())
        self.assertTrue(x['completeWithinScope']); self.assertEqual(x['targets']['A']['directStopAreas'],['r1'])
        self.assertEqual(x['targets']['A']['duplicateAreaMembers'],['r1']); self.assertEqual(x['targets']['B']['directStopAreas'],[])
        self.assertEqual(x['targets']['B']['trainRouteMatches'],['r2']); self.assertEqual(x['targets']['B']['attachmentStatus'],'unresolved-diagnostic-only')
        self.assertEqual(x['trainRouteMatches']['r2']['members'][0]['index'],0)
        self.assertEqual([m['id'] for m in x['stopAreas']['r1']['members'] if m['role']=='stop'],[2,3])
        self.assertEqual(x['targets']['A']['attachmentStatus'],'unresolved-diagnostic-only')
    def test_equal_coords_parallel_grade_yard_disconnected_reverse(self):
        d=fixture(); x=collect(scanner(d),{'A':'n1','B':'n4'},{11})
        self.assertEqual(x['targetAndMemberNodes']['n1']['location'],x['targetAndMemberNodes']['n4']['location'])
        self.assertEqual(x['nodeIncidence']['1'],[{'way':10,'index':0}]); self.assertEqual(x['nodeIncidence']['4'],[{'way':11,'index':0}])
        self.assertIn('service-track',x['rawWays']['w12']['diagnosticFlags']); self.assertIn('lifecycle-review',x['rawWays']['w12']['diagnosticFlags'])
        d['w'][1]['nodes'].reverse(); y=collect(scanner(d),{'A':'n1','B':'n4'},{11})
        self.assertEqual(y['nodeIncidence']['1'],[{'way':10,'index':1}]); self.assertEqual(y['targets']['A']['attachmentStatus'],'unresolved-diagnostic-only')
    def test_missing_source_and_reference(self):
        d=fixture(); d['n'].pop(); x=collect(scanner(d),{'A':'n1','absent':'n99'},{99})
        self.assertFalse(x['completeWithinScope']); self.assertIn('n99',x['missingTypedObjects']); self.assertIn('w99',x['missingTypedObjects']); self.assertIn(6,x['missingRawWayNodeRefs'])
    def test_invalid_locations_and_short_way(self):
        d=fixture(); d['n'][1]['location']=None; d['w'][1]['nodes']=[1]
        x=collect(scanner(d),{'A':'n1'},set())
        self.assertFalse(x['completeWithinScope']); self.assertEqual(x['invalidNodeLocations'],[2]); self.assertEqual(x['invalidRawWays'],[10])
    def test_frozen_scope(self):
        self.assertEqual(set(TARGETS),set(NEAR_WAYS)); self.assertEqual(len(TARGETS),21); self.assertEqual(len(CANDIDATES),535)
        self.assertEqual(len(NEAR_WAYS['INDB']),14); self.assertEqual(len(NEAR_WAYS['DWX']),6)
    def test_missing_version_duplicate_and_truncation(self):
        d=fixture(); d['w'][1]['version']=0
        with self.assertRaises(ValueError): collect(scanner(d),{'A':'n1'},set())
        d=fixture(); d['w'].append(d['w'][1])
        with self.assertRaises(ValueError): collect(scanner(d),{'A':'n1'},set())
        def truncated(*args):
            yield from scanner(fixture())(*args)
            if args[0]=='w': raise IOError('truncated scan')
        with self.assertRaises(IOError): collect(truncated,{'A':'n1'},set())
    def test_source_pin(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=pathlib.Path(tmp); p=root/NAME; c=root/'md5'; data=b'fixture'; p.write_bytes(data)
            md5=hashlib.md5(data).hexdigest(); sha=hashlib.sha256(data).hexdigest(); c.write_text(md5+'  '+NAME+'\n')
            verify_source(p,c,lambda _: 'stamp',(md5,sha,'stamp'))
            with self.assertRaises(ValueError): verify_source(p,c,lambda _: '',(md5,sha,'stamp'))
            c.write_text('0'*32+'  '+NAME+'\n')
            with self.assertRaises(ValueError): verify_source(p,c,lambda _: 'stamp',(md5,sha,'stamp'))
            c.write_text(md5+'  '+NAME+'\n')
            p.write_bytes(b'truncated')
            with self.assertRaises(ValueError): verify_source(p,c,lambda _: 'stamp',(md5,sha,'stamp'))
            p.unlink()
            with self.assertRaises(ValueError): verify_source(p,c,lambda _: 'stamp',(md5,sha,'stamp'))

    def test_real_pbf_if_requested(self):
        import os
        if os.environ.get('REQUIRE_REAL_PBF')!='1': self.skipTest('requires CI osmium tooling')
        import osmium
        with tempfile.TemporaryDirectory() as tmp:
            pbf=pathlib.Path(tmp)/'input.osm.pbf'
            with osmium.SimpleWriter(str(pbf)) as writer:
                for n in (1,2,3): writer.add_node(osmium.osm.mutable.Node(id=n,version=1,location=(0.01*n,0)))
                writer.add_way(osmium.osm.mutable.Way(id=1,version=1,tags={'railway':'rail'},nodes=[1,2]))
                writer.add_way(osmium.osm.mutable.Way(id=2,version=1,tags={'railway':'rail','service':'yard'},nodes=[2,3]))
                writer.add_relation(osmium.osm.mutable.Relation(id=1,version=1,tags={'public_transport':'stop_area'},members=[('n',1,'station'),('n',2,'stop')]))
            stats=[]; x=collect(reader(pbf,stats),{'A':'n1'},{1})
            self.assertTrue(x['completeWithinScope']); self.assertEqual(x['targets']['A']['directStopAreas'],['r1']); self.assertEqual(x['rawWays']['w2']['nodes'],[2,3])
            self.assertEqual([p['scanned'] for p in stats],[1,1,2,3]); self.assertTrue(all(p['completed'] for p in stats))


if __name__=='__main__': unittest.main()
