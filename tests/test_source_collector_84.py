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

    def test_missing_station_and_conflicting_mode(self):
        rows=self.rows()
        station=int(TARGETS['RTM'][1:])
        rows['n']=[n for n in rows['n'] if n['id']!=station]
        x=collect(lambda k:iter(rows[k]))
        self.assertEqual(x['candidateStationStops']['RTM'],['n11'])
        self.assertEqual(x['stationStops']['RTM'],[])
        self.assertEqual(x['stationIdentityStatus']['RTM'],'unknown-missing-station')
        rows['n'].append(obj('n',station,{'railway':'station','subway':'yes'}))
        x=collect(lambda k:iter(rows[k]))
        self.assertEqual(x['stationStops']['RTM'],[])
        self.assertEqual(x['stationIdentityStatus']['RTM'],'unknown-mode-or-identity')

    def test_way_station_typed_identity(self):
        rows=self.rows()
        nad=int(TARGETS['NAD'][1:])
        rows['r'].append(obj('r',35,{'public_transport':'stop_area'},members=[
            member('w',nad),member('n',11,'stop')]))
        rows['n'].append(obj('n',nad,{'railway':'station'}))
        x=collect(lambda k:iter(rows[k]))
        self.assertEqual(x['stationStops']['NAD'],[])
        self.assertEqual(x['candidateStationStops']['NAD'],['n11'])
        rows['w'].append(obj('w',nad,{'railway':'station'},nodes=[12,13]))
        x=collect(lambda k:iter(rows[k]))
        self.assertEqual(x['stationStops']['NAD'],['n11'])
        self.assertEqual(x['stationIdentityStatus']['NAD'],'typed-station-observed')

    def test_incidence_duplicates_and_cross_pass_conflicts(self):
        rows=self.rows()
        self.assertEqual(collect(lambda k:iter(rows[k]))['nodes']['n11']['version'],1)
        rows['n'].append(obj('n',12))
        with self.assertRaisesRegex(ValueError,'duplicate relevant node'):
            collect(lambda k:iter(rows[k]))
        rows['n'].pop()
        passes=0
        def scan(k):
            nonlocal passes
            if k=='n':
                passes+=1
            for row in rows[k]:
                yield dict(row,version=2) if k=='n' and passes==2 and row['id']==11 else row
        with self.assertRaisesRegex(ValueError,'conflicting node across passes'):
            collect(scan)

    def test_missing_area_and_restriction_members(self):
        rows=self.rows()
        rows['r'][0]['members'].append(member('w',87,'platform'))
        rows['r'][2]['members'].append(member('r',88,'via'))
        x=collect(lambda k:iter(rows[k]))
        for key in ('w87','r88','w22'):
            self.assertIn(key,x['missingReferences'])

    def test_missing_expected_reread(self):
        rows=self.rows()
        passes=0
        def scan(k):
            nonlocal passes
            if k=='n':
                passes+=1
            for row in rows[k]:
                if k=='n' and passes==2 and row['id']==11:
                    continue
                yield row
        with self.assertRaisesRegex(ValueError,'missing expected cross-pass'):
            collect(scan)

    def test_identity_and_additional_mode_conflicts(self):
        for tags in ({'railway:ref':'WRONG'}, {'name:en':'Different Station'},
                     {'tram':'yes'}, {'station':'monorail'}, {'funicular':'yes'}):
            with self.subTest(tags=tags):
                rows=self.rows()
                rows['n'][0]['tags'].update(tags)
                x=collect(lambda k:iter(rows[k]))
                self.assertEqual(x['candidateStationStops']['RTM'],['n11'])
                self.assertEqual(x['stationStops']['RTM'],[])
        rows=self.rows()
        rows['n'][0]['tags'].update({'name:en':'Ratlam Junction','railway:ref':'RTM'})
        self.assertEqual(collect(lambda k:iter(rows[k]))['stationStops']['RTM'],['n11'])
        rows['n'][1]['tags']['tram']='yes'
        self.assertEqual(collect(lambda k:iter(rows[k]))['stationStops']['RTM'],[])

    def test_aggregate_caps(self):
        for cap in ('MAX_TOTAL_ROWS','MAX_TOTAL_MEMBERS','MAX_TOTAL_BYTES'):
            with self.subTest(cap=cap), patch('source_collector_84.'+cap,1):
                rows=self.rows()
                with self.assertRaisesRegex(ValueError,'aggregate'):
                    collect(lambda k:iter(rows[k]))
        x=collect(lambda k:iter(self.rows()[k]))
        self.assertEqual(x['retainedBudget']['rows'],
                         sum(len(x[k]) for k in ('areas','routes','ways','nodes','restrictions')))
        self.assertGreater(x['retainedBudget']['bytes'],0)

if __name__=='__main__': unittest.main()
