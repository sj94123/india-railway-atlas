"""Audit all raw ways incident on explicit stop nodes; never resolve anchors."""
from collections import Counter


def explicit_stop_ids(inventory):
    ids = set()
    for relation in inventory['relations']:
        for member in relation['members']:
            if member['type'] != 'n':
                continue
            obj = inventory['memberInventory'].get('n' + str(member['id']))
            if obj is None or member['role'] in ('stop', 'stop_entry_only', 'stop_exit_only') or (
                obj['tags'].get('railway') == 'stop' or obj['tags'].get('public_transport') == 'stop_position'
            ):
                ids.add(member['id'])
    return ids


def collect_incidence(stop_ids, ways):
    """One streaming pass; retain all occurrences, even nonrail/excluded ways.

    Each way is (id, version, tags, ordered node IDs). Do not filter on tags.
    Missing raw stop records are accounted for by the caller's member inventory.
    """
    ids = set(stop_ids)
    rows = {str(n): [] for n in sorted(ids)}
    seen = set()
    scanned = 0
    for wid, version, tags, nodes in ways:
        scanned += 1
        hits = [(i, n) for i, n in enumerate(nodes) if n in ids]
        if not hits:
            continue
        if wid in seen:
            raise ValueError('duplicate incident way ID')
        seen.add(wid)
        for i, n in hits:
            rows[str(n)].append({'wayId': wid, 'version': version, 'tags': dict(tags),
                                 'nodeIndex': i, 'nodeCount': len(nodes),
                                 'previousNode': nodes[i-1] if i else None,
                                 'nextNode': nodes[i+1] if i+1 < len(nodes) else None})
    for incidences in rows.values():
        incidences.sort(key=lambda row: (row['wayId'], row['nodeIndex']))
    return {'schemaVersion': 1, 'scope': 'all raw ways, not eligibility or anchor proof',
            'waysScanned': scanned, 'incidentWayCount': len(seen),
            'stopNodeCount': len(ids), 'nodesWithNoIncidentWay': sum(not v for v in rows.values()),
            'nodes': rows, 'createsGraphEdges': False}


def scan_raw_ways(path, inventory):
    import osmium
    def ways():
        for way in osmium.FileProcessor(str(path), osmium.osm.WAY):
            yield way.id, way.version, dict(way.tags), [node.ref for node in way.nodes]
    return collect_incidence(explicit_stop_ids(inventory), ways())


def claim_coverage(claims):
    """Denominator is all retained station IDs, not just relation claims."""
    rows = claims['stations']
    total = claims['stationCount']
    if type(total) is not int or total < len(rows):
        raise ValueError('invalid station denominator')
    counts = Counter(row['status'] for row in rows.values())
    if set(counts) - {'unresolved', 'explicit-claim-pending-incidence'}:
        raise ValueError('unexpected pre-incidence claim status')
    counts['no-retained-explicit-claim'] = total - len(rows)
    return {'stationCount': total, 'counts': dict(sorted(counts.items())),
            'automaticAnchorsEstablished': 0}
