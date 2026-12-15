import re
"""Audit all raw ways incident on explicit stop nodes; never resolve anchors."""
from collections import Counter


def restriction_tags(t):
    return {k:v for k,v in dict(t).items() if re.search('^(?:access|oneway|direction|train|rail|railway:(?:access|direction|preferred_direction|bidirectional|oneway)|vehicle|motor_vehicle|foot|bicycle|horse|motorcar|motorcycle|bus|psv|hgv|goods|taxi|tram|light_rail|subway|freight|passenger)(?::|$)',k) or re.search('(?:^|:)(?:conditional|forward|backward)$',k)}

GRAPH_TAGS = 'railway service gauge network operator station construction proposed disused abandoned construction:railway proposed:railway disused:railway abandoned:railway bridge tunnel layer'.split()


def routing_incidence(report, claims):
    """Sparse runtime evidence for explicit pending claims; never a resolved anchor."""
    ids = {stop['nodeId'] for row in claims['stations'].values()
           if row['status'] == 'explicit-claim-pending-incidence'
           for claim in row['claims'] for stop in claim['stopMembers']}
    return {'schemaVersion': 1, 'sourceSha256': claims['sourceSha256'],
            'filteredInputSha256': claims['filteredInputSha256'],
            'nodes': {n: report['nodes'][n] for n in sorted(ids)}}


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
    ids = explicit_stop_ids(inventory)
    def ways():
        for way in osmium.FileProcessor(str(path), osmium.osm.WAY):
            # Keep osmium views only for the current iteration. Materialize the
            # full node list and tags only for a way incident on a stop.
            nodes = [node.ref for node in way.nodes] if any(node.ref in ids for node in way.nodes) else ()
            yield way.id, way.version, way.tags, nodes
    return collect_incidence(ids, ways())


def claim_coverage(claims, stations):
    """Denominator is all retained station IDs, not just relation claims."""
    rows = claims['stations']
    total = claims['stationCount']
    ids = {str(row['id']) for row in stations}
    if (type(total) is not int or len(ids) != len(stations) or total != len(ids)
            or not set(rows) <= ids):
        raise ValueError('invalid station denominator or claim identity')
    counts = Counter(row['status'] for row in rows.values())
    if set(counts) - {'unresolved', 'explicit-claim-pending-incidence'}:
        raise ValueError('unexpected pre-incidence claim status')
    counts['no-retained-explicit-claim'] = total - len(rows)
    return {'stationCount': total, 'counts': dict(sorted(counts.items())),
            'automaticAnchorsEstablished': 0}


def checked_incidence(report, inventory, claims, stations, way_audit, graph_rows):
    """Reconcile a sparse raw scan with emitted graph indices, not route eligibility.

    Raw completeness is proved only by running the scan on the bound PBF.
    Offline verification can detect contradictory retained records and missing
    graph occurrences; it cannot independently prove excluded-way completeness.
    """
    def need(ok, message):
        if not ok:
            raise ValueError('raw incidence: ' + message)

    def positive(value):
        return type(value) is int and value > 0

    ids = {str(n) for n in explicit_stop_ids(inventory)}
    need(type(report) is dict and set(report) == {
        'schemaVersion', 'scope', 'waysScanned', 'incidentWayCount',
        'stopNodeCount', 'nodesWithNoIncidentWay', 'nodes', 'createsGraphEdges'
    } and type(report['schemaVersion']) is int and report['schemaVersion'] == 1
        and report['scope'] == 'all raw ways, not eligibility or anchor proof'
        and report['createsGraphEdges'] is False, 'schema mismatch')
    nodes = report['nodes']
    need(type(nodes) is dict and set(nodes) == ids, 'stop ID set mismatch')
    raw_positions = {}
    way_meta = {}
    for node, rows in nodes.items():
        need(type(rows) is list, 'invalid stop rows')
        keys = []
        for r in rows:
            need(type(r) is dict and set(r) == {'wayId', 'version', 'tags', 'nodeIndex',
                 'nodeCount', 'previousNode', 'nextNode'}, 'invalid row shape')
            w, i, n = r['wayId'], r['nodeIndex'], r['nodeCount']
            need(positive(w) and type(r['version']) is int and r['version'] >= 0
                 and positive(n) and type(i) is int and 0 <= i < n
                 and type(r['tags']) is dict
                 and all(type(k) is str and type(v) is str for k,v in r['tags'].items()),
                 'invalid way or index')
            for adjacent, endpoint in ((r['previousNode'], i == 0), (r['nextNode'], i == n-1)):
                need(adjacent is None if endpoint else positive(adjacent), 'invalid adjacent node')
            key = (w,i)
            need(key not in raw_positions, 'duplicate raw position')
            keys.append(key)
            raw_positions[key] = (node,r)
            metadata = (r['version'], n, r['tags'])
            need(w not in way_meta or way_meta[w] == metadata, 'inconsistent incident way metadata')
            way_meta[w] = metadata
            audited = way_audit.get(str(w))
            need(audited is None or audited['vertices'] == n, 'source way vertex count mismatch')
        need(keys == sorted(keys), 'noncanonical incident row order')
    for key in ('waysScanned','incidentWayCount','stopNodeCount','nodesWithNoIncidentWay'):
        need(type(report[key]) is int and report[key] >= 0, 'invalid count')
    need(report['incidentWayCount'] == len(way_meta) <= report['waysScanned']
         and report['stopNodeCount'] == len(ids)
         and report['nodesWithNoIncidentWay'] == sum(not r for r in nodes.values()), 'count mismatch')
    # Check adjacent occurrences that are also explicit stops, including excluded ways.
    for (w,i),(node,r) in raw_positions.items():
        for offset,neighbor in ((-1,r['previousNode']),(1,r['nextNode'])):
            other = raw_positions.get((w,i+offset))
            if neighbor is not None and str(neighbor) in ids:
                need(other is not None and other[0] == str(neighbor), 'missing adjacent raw stop')
            if other is not None:
                need(str(neighbor) == other[0], 'contradictory adjacent raw stop')
    observed = set()
    for way in graph_rows:
        w, geom = way['id'], way['geometry']
        for offset,p in enumerate(geom):
            key = (w,p['vertexIndex'])
            node = p['nodeId']
            if node not in ids and key not in raw_positions:
                continue
            entry = raw_positions.get(key)
            need(entry is not None and entry[0] == node, 'graph/raw stop position mismatch')
            r = entry[1]
            need(all(r['tags'].get(k) == way.get('tags', {}).get(k) for k in GRAPH_TAGS),
                 'raw/graph classification tag mismatch')
            need(restriction_tags(r['tags']) == restriction_tags(way.get('tags', {})),
                 'raw/graph restriction tag mismatch')
            if offset:
                need(str(r['previousNode']) == geom[offset-1]['nodeId'], 'graph previous node mismatch')
            if offset+1 < len(geom):
                need(str(r['nextNode']) == geom[offset+1]['nodeId'], 'graph next node mismatch')
            observed.add(key)
    for (w,i) in raw_positions:
        audit = way_audit.get(str(w))
        expected = audit is not None and any(start <= i < start+length for start,length in audit['runs'])
        need(((w,i) in observed) == expected, 'missing or unexpected emitted stop position')
    return {
        'coverage': claim_coverage(claims, stations),
        'rawStopOccurrences': len(raw_positions),
        'emittedStopOccurrences': len(observed),
        'notEmittedStopOccurrences': len(raw_positions)-len(observed),
        'automaticAnchorsEstablished': 0,
        'officialVerification': False,
        'scope': 'emitted geometry crosscheck only; not eligible track or automatic routing proof'
    }
