import unittest
from raw_stop_incidence import collect_incidence, explicit_stop_ids, claim_coverage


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
        result = claim_coverage(claims)
        self.assertEqual(result['counts']['no-retained-explicit-claim'], 98)
        self.assertEqual(result['automaticAnchorsEstablished'], 0)
        with self.assertRaises(ValueError):
            claim_coverage({**claims, 'stationCount': 1})
        with self.assertRaises(ValueError):
            claim_coverage({'stationCount': 1, 'stations': {'1': {'status': 'resolved'}}})


if __name__ == '__main__':
    unittest.main()
