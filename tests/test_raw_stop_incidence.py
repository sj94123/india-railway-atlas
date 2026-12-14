import unittest
import pathlib
import tempfile
import sys
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / 'scripts'))
from raw_stop_incidence import collect_incidence, explicit_stop_ids, claim_coverage, checked_incidence, scan_raw_ways


class RawStopIncidenceTest(unittest.TestCase):
    def test_all_way_types_and_repeated_occurrences(self):
        report = collect_incidence({2, 7}, iter([
            (10, 1, {'railway': 'rail'}, [1, 2, 3, 2]),
            (11, 2, {'railway': 'construction'}, [2, 4]),
            (12, 3, {'railway': 'subway'}, [5, 2]),
            (13, 1, {'highway': 'service'}, [2, 6]),
            (14, 1, {}, [8, 9]),
        ]))
        self.assertEqual(report['waysScanned'], 5)
        self.assertEqual(report['incidentWayCount'], 4)
        self.assertEqual(report['nodesWithNoIncidentWay'], 1)
        self.assertEqual(report['nodes']['7'], [])
        rows = report['nodes']['2']
        self.assertEqual([(r['wayId'], r['nodeIndex']) for r in rows], [(10, 1), (10, 3), (11, 0), (12, 1), (13, 0)])
        self.assertEqual((rows[0]['previousNode'], rows[0]['nextNode']), (1, 3))
        self.assertIsNone(rows[1]['nextNode'])
        self.assertIsNone(rows[2]['previousNode'])
        self.assertFalse(report['createsGraphEdges'])

    def test_duplicate_incident_way_rejected(self):
        with self.assertRaisesRegex(ValueError, 'duplicate'):
            collect_incidence({2}, [(10, 1, {}, [2]), (10, 2, {}, [2, 3])])

    def test_typed_member_and_missing_or_malformed_stop(self):
        inventory = {'relations': [{'members': [
            {'type': 'w', 'id': 2, 'role': 'stop'},
            {'type': 'n', 'id': 3, 'role': 'stop'},
            {'type': 'n', 'id': 4, 'role': 'platform'},
            {'type': 'n', 'id': 5, 'role': ''},
        ]}], 'memberInventory': {'n4': {'tags': {}}, 'n5': {'tags': {'railway': 'stop'}}}}
        self.assertEqual(explicit_stop_ids(inventory), {3, 5})

    def test_full_station_denominator_and_zero_anchor_claim(self):
        claims = {'stationCount': 100, 'stations': {'1': {'status': 'unresolved'}, '2': {'status': 'explicit-claim-pending-incidence'}}}
        stations = [{'id': i} for i in range(1,101)]
        result = claim_coverage(claims, stations)
        self.assertEqual(result['counts']['no-retained-explicit-claim'], 98)
        self.assertEqual(result['automaticAnchorsEstablished'], 0)
        with self.assertRaises(ValueError):
            claim_coverage({**claims, 'stationCount': 1}, stations)
        with self.assertRaises(ValueError):
            claim_coverage(claims, [{'id': i} for i in range(2,102)])
        with self.assertRaises(ValueError):
            claim_coverage({'stationCount': 1, 'stations': {'1': {'status': 'resolved'}}}, [{'id': 1}])


    def test_raw_pbf_and_graph_crosscheck(self):
        import osmium
        inventory = {'relations': [{'members': [{'type':'n','id':2,'role':'stop'}]}],
                     'memberInventory': {'n2': {'tags': {'railway':'stop'}}}}
        ways = [(10, {'railway':'rail'}, [1,2,3,2]),
                (11, {'railway':'construction'}, [2,4]),
                (12, {'highway':'service'}, [5,2]),
                (13, {}, [5,6])]
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / 'source.osm.pbf'
            with osmium.SimpleWriter(str(path)) as writer:
                for n in range(1,7):
                    writer.add_node(osmium.osm.mutable.Node(id=n, version=1, location=(77+n*.001,22)))
                for w,t,nodes in ways:
                    writer.add_way(osmium.osm.mutable.Way(id=w,version=1,tags=t,nodes=nodes))
            report = scan_raw_ways(path, inventory)
        self.assertEqual(report, collect_incidence({2}, [(w,1,t,n) for w,t,n in ways]))
        claims = {'stationCount': 1, 'stations': {}}
        stations = [{'id':1}]
        audit = {'10': {'vertices':4, 'runs':[[0,4]]}}
        graph = [{'id':10, 'tags':{'railway':'rail'}, 'geometry':[{'nodeId':str(n),'vertexIndex':i}
                                      for i,n in enumerate([1,2,3,2])]}]
        result = checked_incidence(report, inventory, claims, stations, audit, graph + graph)
        self.assertEqual((result['rawStopOccurrences'],result['emittedStopOccurrences']), (4,2))
        self.assertEqual(result['automaticAnchorsEstablished'],0)
        import copy
        bad = copy.deepcopy(report)
        for row in bad['nodes']['2']:
            if row['wayId'] == 10: row['tags']['railway'] = 'construction'
        with self.assertRaisesRegex(ValueError,'classification tag mismatch'):
            checked_incidence(bad, inventory, claims, stations, audit, graph)
        bad = copy.deepcopy(report)
        bad['nodes']['2'][0]['previousNode'] = 99
        with self.assertRaisesRegex(ValueError,'graph previous node mismatch'):
            checked_incidence(bad, inventory, claims, stations, audit, graph)
        with self.assertRaisesRegex(ValueError,'missing or unexpected emitted'):
            checked_incidence(report, inventory, claims, stations, audit, [])
        bad = copy.deepcopy(report)
        bad['nodes']['2'].pop(0)
        with self.assertRaisesRegex(ValueError,'graph/raw stop position mismatch'):
            checked_incidence(bad, inventory, claims, stations, audit, graph)


if __name__ == '__main__':
    unittest.main()
