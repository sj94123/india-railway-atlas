import unittest
from source_audit_83 import (ordered_chain, exact_stop_keys, summary_bytes, checksum_record,
                             TARGETS, CONTROLS)

def way(i, ns, **tags):
    return {'type':'w','id':i,'version':1,'nodes':ns,
            'tags':{'railway':'rail',**tags}}

def member(i, role='', kind='w'):
    return {'type':kind,'id':i,'role':role}

class Tests(unittest.TestCase):
    def run_chain(self, ways, members=None, existing=None):
        return ordered_chain(members or [member(10),member(11)],
                             {'w'+str(w['id']):w for w in ways},
                             {1,2,3,4,5,6} if existing is None else existing,1,4)
    def test_unique_and_reversed_storage(self):
        for b in ([3,4],[4,3]):
            r=self.run_chain([way(10,[1,2,3]),way(11,b)])
            self.assertEqual(r['status'],'positive-physical-observation')
            self.assertEqual(r['ways'][1]['nodes'],[3,4])
    def test_missing_disconnected_branch(self):
        self.assertEqual(self.run_chain([way(10,[1,2,3])])['reason'],'missing-way')
        self.assertEqual(self.run_chain([way(10,[1,2]),way(11,[3,4])])['status'],'negative')
        self.assertEqual(self.run_chain([way(10,[1,2,3]),way(11,[2,4])])['status'],'negative')
        self.assertEqual(self.run_chain([way(10,[1,2,3]),way(11,[3,4])],existing={1,2,4})['reason'],'missing-node')
    def test_mode_restriction_direction(self):
        for tags in ({'railway':'subway'},{'access':'private'},{'service':'yard'},
                     {'construction':'rail'},{'oneway':'-1'},{'access:conditional':'no @ (night)'}):
            self.assertNotEqual(self.run_chain([way(10,[1,2,3]),way(11,[3,4],**tags)])['status'],
                                'positive-physical-observation')
        self.assertNotEqual(self.run_chain([way(10,[1,2,3]),way(11,[3,4])],
                                          [member(10,'backward'),member(11)])['status'],
                            'positive-physical-observation')
    def test_typed_identity_and_mode_conflict(self):
        a={'members':[member(1,'','n'),member(2,'stop','n'),member(3,'stop','n'),member(4,'stop','n')]}
        nodes={'n2':{'tags':{'public_transport':'stop_position','train':'yes'}},
               'n3':{'tags':{'public_transport':'stop_position','train':'yes','subway':'yes'}},
               'n4':{'tags':{'railway':'station','ref':'2'}}}
        self.assertEqual(exact_stop_keys(a,'n1',nodes),{'n2'})
        self.assertEqual(exact_stop_keys(a,'w1',nodes),set())
        self.assertEqual(len(TARGETS),6)
        self.assertEqual(len(CONTROLS),3)
    def test_summary_missing_oversize_and_checksum(self):
        with self.assertRaises(ValueError): summary_bytes({})
        report=dict(schema='fresh-source-evidence-v1',source={'a':1},targets={'a':1},pairs={'a':1},scanPasses=[1])
        self.assertIn(b'SHA256',summary_bytes(report))
        report['oversize']='x'*(768*1024)
        with self.assertRaises(ValueError): summary_bytes(report)
        name='india-261215.osm.pbf'; digest='a'*32
        self.assertEqual(checksum_record(digest+'  '+name+'\n',name,digest),digest)
        with self.assertRaises(ValueError): checksum_record('b'*32+'  '+name,name,digest)
        with self.assertRaises(ValueError): checksum_record(digest+'  india-latest.osm.pbf',name,digest)

if __name__=='__main__': unittest.main()
