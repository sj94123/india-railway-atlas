import unittest
from unittest.mock import patch
from source_collector_84 import collect
from source_audit_83 import TARGETS

def obj(kind,i,tags=None,**kw):
    return dict(type=kind,id=i,version=1,tags=tags or {},**kw)

def member(kind,i,role=''):
    return dict(type=kind,id=i,role=role)

class Collector(unittest.TestCase):
    def rows(self):
        station=int(TARGETS['RTM'][1:])
        return {
            'n':[obj('n',station,{'railway':'station'}),
                 obj('n',11,{'public_transport':'stop_position','train':'yes'}),
                 obj('n',12),obj('n',13),obj('n',99)],
            'w':[obj('w',21,{'railway':'rail'},nodes=[11,12,13]),
                 obj('w',22,{'railway':'rail'},nodes=[99,12])],
            'r':[obj('r',31,{'public_transport':'stop_area'},members=[
                      member('n',station),member('n',11,'stop')]),
                 obj('r',32,{'type':'route','route':'train'},members=[
                      member('n',11,'stop'),member('w',21)]),
                 obj('r',33,{'type':'restriction'},members=[
                      member('w',21,'from'),member('n',12,'via'),member('w',22,'to')]),
                 obj('r',34,{'type':'route','route':'subway'},members=[member('n',11,'stop')])]
        }
    def test_typed_exact_and_restriction(self):
        rows=self.rows()
        x=collect(lambda k:iter(rows[k]))
        self.assertEqual(x['stationStops']['RTM'],['n11'])
        self.assertEqual(x['stationStops']['NAD'],[])
        self.assertEqual(set(x['routes']),{'r32'})
        self.assertEqual(set(x['restrictions']),{'r33'})
        self.assertEqual(x['restrictionStatus'],'not-evaluated')
        self.assertEqual(x['status'],'observations-only')
        self.assertEqual(x['ways']['w21']['nodes'],[11,12,13])
        self.assertNotIn('w22',x['ways'])
        self.assertNotIn('n99',x['nodes'])
        self.assertEqual(len(x['scanPasses']),6)
    def test_missing_and_truncated(self):
        rows=self.rows()
        rows['n']=[n for n in rows['n'] if n['id']!=12]
        self.assertIn('n12',collect(lambda k:iter(rows[k]))['missingReferences'])
        def broken(k):
            yield from rows[k]
            raise IOError('truncated input')
        with self.assertRaises(IOError): collect(broken)
    def test_duplicate_and_caps(self):
        rows=self.rows()
        rows['r'].append(rows['r'][0])
        with self.assertRaises(ValueError): collect(lambda k:iter(rows[k]))
        rows=self.rows()
        with patch('source_collector_84.MAX_ROWS',1):
            with self.assertRaises(ValueError): collect(lambda k:iter(rows[k]))
        with patch('source_collector_84.MAX_MEMBERS',1):
            with self.assertRaises(ValueError): collect(lambda k:iter(rows[k]))

if __name__=='__main__': unittest.main()
