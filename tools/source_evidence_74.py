"""Read-only, exact #74 source diagnostic. No station attachment is accepted here."""
import argparse
import hashlib
import json
import math
import pathlib
import re
import subprocess

NAME = 'india-261213.osm.pbf'
MD5 = '422813601a8e86afa94d1670004da35a'
SHA = '837238b8e182afb83821a2b4970079bd1504f887db7596455c2af00aa8e942e0'
STAMP = '2026-12-13T21:20:59Z'
BINDING = '61cb1162b7e45690e97c3da1bf419b69aa9e8bf6846722f86fc33391c75640f9'
CAP = 5 * 1024**2
TARGETS = dict(INDB='n560706957', DWX='n664210317', UJN='n664194936',
    MKC='n664256999', RTM='n747164567', NAD='w1363299986', BPL='n12088458538',
    BSL='n2669107246', NDLS='n6131069513', GZB='n6354716753', MMCT='n2630075008',
    NZM='n1988585233', CSMT='n12176277888', HWH='n3321321335', GHY='n2669094329',
    BRC='n2669085037', ST='n414782961', BVI='n3347009325', JL='n606355995',
    NK='n794350354', BEGUMPET_CONTROL='n2461447890')
HISTORICAL_CANDIDATES = {1534503410,207555742,1157765264,667914848,60144825,807749573,
    372800724,202307555,1316288836,807549712,312031917,1314987916,1318071812,
    966956028,1328060987,376043042,399105841,359268684,817638544}

# Frozen from the checksum-verified #74 mapped snapshot, not a claim or selection.
# All mapped segments intersecting a conservative +/-0.008 degree station box.
NEAR_WAYS = json.loads('''{"BEGUMPET_CONTROL":[28476534,238298643,238298644,238298647,238298648,318606409,366813661,366813664,817638530,817638533,817638544,817638545,826136276,826136277,826136278],"BPL":[207479610,363118035,367988834,372800724,385385928,403233237,403233244,403233245,403233249,403233252,403233253,654286677,654286678,654286692,661800940,807787039,807787040,807787041,807787042,807787043,807787044,807787053,807789126,807910707,807910708,807910709,807910710,807910712,807910715,807910716,807912130,807912131,807912134,1268274961,1478824534,1478824535,1478824536],"BRC":[29548905,719057030,719057031,730443610,849474580,849474581,914022134,914023379,914029667,914029913,966956025,966956027,966956028,966956029,966956030,1203052760,1311243637,1311243643,1311243644,1311408263,1311408264,1311408265,1314235072,1314235077,1314251559,1314251563],"BSL":[202307429,202307431,202307476,202307481,202307555,661625629,661625633,816299306,816307347,816307348,816307349,816307352,816307354,816335113,816335114,816335128,816335130,1456707182,1470019704,1470019705,1484357383,1484357384],"BVI":[327887405,376043039,376043040,376043042,376179390,807612534,807612538,807612539,807612562,807612567,807612568,807612569,807621189,807621191,807621192,807621193,807624967,807624968,807624971,837639534,1353353324,1475099418,1475099419,1475099420,1475099421,1475099422,1475099423,1475099427],"CSMT":[89184241,107442920,107442932,207358990,207358994,207358995,207358996,207430190,207430192,207430194,207555573,236364884,236364887,398298058,398298059,398298060,398298061,398327030,398327035,603992611,603992612,643740441,643740452,802938668,802938669,807900822,807900823,807900824,807900825,817667264,817667265,817667266,817667267,817667269,817667270,837482208,842279912,842279913,1311243662,1314727593,1314727594,1314924764,1314987852,1314987854,1314987855,1314987856,1314987857,1314987858,1314987909,1314987910,1314987915,1314987916,1315478112,1315478113,1315478114,1315478115,1315478118,1315478119,1315478120,1315478121,1315478122,1315478123,1315478124,1315478125,1315621090,1315621091,1315621092,1315621093],"DWX":[207555742,392431384,1032864409,1534552346,1534552347,1534796295],"GHY":[44638941,513505966,760837528,761084556,761107607,761114396,761311135,761311136,761335122,1318071803,1318071804,1318071805,1318071806,1318071809,1318071812],"GZB":[45098265,45098313,76568777,76568880,516903120,516903126,516903128,662134399,799466953,799497117,799497118,836642077,1219282709,1316288836,1316288840,1317579124,1317579125,1317691011,1317691012,1317691015,1319740122,1450883301],"HWH":[52153094,52153103,92642074,101750929,103045796,103045803,371954057,372219772,412339544,521495092,617122566,617133913,617133916,810424744,810424745,810424752,810424753,810424759,810426964,810426965,810449229,810449231,810449241,810449242,810449243,825859754,825859755,825859757,1311347646,1311347647,1311347688],"INDB":[91665169,191817151,191943275,736449096,736449097,740113171,770241622,770241636,770241637,1254883788,1254883789,1534503408,1534503409,1534503410],"JL":[59471407,286890434,286890435,286890437,286890440,399105839,399105841,399105851,807900816,807900817,1456661102,1456661103,1456661104,1456661106,1456661108,1456661110,1456661112,1484357382,1484357385,1484357386],"MKC":[78320196,132220849,207512869,207512878,667914848,770395951,770395952,770395953,770395954,770395955],"MMCT":[42310693,42310694,42319062,42319653,48902759,48902760,48903704,107607532,107607548,207565912,207565913,207565918,802980125,802986753,807549704,807549705,807549706,807549707,807549710,807549711,807549712,807549713,988437839,990992601,990992602,990992603,1311243638,1311243639,1311243640,1311279039,1311279040,1311279041],"NAD":[60144815,207559267,207559272,207560677,207560678,807655211,807655224,807655225,807655226,807655227,807655228,807655229,807655230,807655231,807655232,807655234,807749570,807749571,807749572,807749573],"NDLS":[34940854,34940855,77366955,77366962,77366967,77366980,77366984,77595117,77595131,77601860,205875691,619497105,619497107,619497109,619497113,654286679,661930362,818377314,818377315,818377316,818377325,818377326,818377327,818377328,818377329,818377330,818377331,818915040,818915041,818915050,922460952,922460953,1186253184,1186253185,1186253186,1305324004,1305324005,1305324006,1305324007,1311347654,1311347686,1316288829,1316288830,1316288831,1317674186,1317674192,1317674193,1317691005,1317691006,1317691007,1317691008,1317691009,1317691016,1317691017,1318209074,1318346809,1318346810,1318346811,1318346835,1318346836,1318346837,1318346838,1491571222],"NK":[244751345,359268684,778495789],"NZM":[77011084,77011087,77011112,77015774,77015775,77015776,77015789,77015793,77015808,77015818,77015821,77015845,77015846,188228342,188228346,188228348,312031914,312031917,312031918,582873041,582873042,619497116,619497118,662332939,807640224,807900811,807900812,817584044,826105514,1070790678,1187064675,1253189598,1305175460,1305175461,1305175462,1311279042,1311279043,1311279044,1313240070,1463425459,1465368135,1465368136,1465368151,1483765053,1483765054],"RTM":[60144795,60144799,60144825,78315659,207559269,207567247,364786358,659999138,661816452,661988099,694743204,710528029,770612935,770612939,770612944,770612945,806549015,807762477,807762478,807762479,870747646,1530442828,1545089484,1545089485],"ST":[34137924,227398471,807762482,807762483,1274163785,1274163787,1274163792,1328060790,1328060791,1328060792,1328060793,1328060987,1328060988,1328060989,1328060990],"UJN":[52121982,60144816,207555739,207555747,207555748,207555772,699177854,870401810,1157765264,1157765265,1535152852,1535152855,1535165776,1535165777,1535165778,1535165779,1535165780,1535165781,1535165783]}''')
CANDIDATES = HISTORICAL_CANDIDATES | {way for ids in NEAR_WAYS.values() for way in ids}


def require(ok, msg):
    if not ok:
        raise ValueError(msg)


def digests(path):
    a, b = hashlib.md5(), hashlib.sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024**2), b''):
            a.update(chunk); b.update(chunk)
    return a.hexdigest(), b.hexdigest()


def verify_source(path, checksum, header, expected=(MD5, SHA, STAMP)):
    md5, sha, stamp = expected
    require(path.is_file() and path.name == NAME and 0 < path.stat().st_size <= 2**31,
            'missing, wrong-name or oversized source')
    require(checksum.is_file() and checksum.stat().st_size <= 65536, 'missing/oversized checksum')
    match = re.fullmatch(r'([0-9a-fA-F]{32}) [ *]([^\r\n]+)\r?\n?', checksum.read_text(encoding='ascii'))
    require(match and match[2] == NAME and match[1].lower() == md5, 'provider checksum mismatch')
    require(digests(path) == (md5, sha), 'source checksum mismatch')
    require(header(path) == stamp, 'source replication timestamp mismatch')


def key(record):
    k = record['type'] + str(record['id'])
    require(re.fullmatch(r'[nwr][1-9][0-9]*', k) and type(record['version']) is int
            and record['version'] > 0, 'invalid typed source identity/version')
    return k


def member_key(member):
    k = member['type'] + str(member['id'])
    require(re.fullmatch(r'[nwr][1-9][0-9]*', k), 'invalid typed member reference')
    return k


def store(dest, row):
    k = key(row)
    require(k not in dest, 'duplicate typed source record: ' + k)
    dest[k] = row


def way_flags(row):
    t = row['tags']; flags = ['diagnostic-only-not-an-attachment']
    if t.get('railway') not in ('rail', 'narrow_gauge'): flags.append('not-operational-rail-tag')
    if t.get('service'): flags.append('service-track')
    if any(t.get(k) for k in ('construction','proposed','disused','abandoned','construction:railway',
                              'proposed:railway','disused:railway','abandoned:railway')): flags.append('lifecycle-review')
    if not (t.get('network') or t.get('operator')): flags.append('network-operator-unknown')
    if not t.get('gauge'): flags.append('gauge-unknown')
    return flags


def collect(scan, targets=TARGETS, candidate_ids=CANDIDATES):
    """scan(kind, ids, incident, relation_tag) exhausts the specified raw entity pass."""
    wanted = set(targets.values()); areas = {}; routes = {}; members = {}; ways = {}; nodes = {}
    for row in scan('r', set(), set(), 'area'):
        if wanted.intersection(map(member_key, row['members'])):
            store(areas, row)
            require(len(areas) <= 10000, 'stop-area scope too large')
    direct = {member_key(m) for row in areas.values() for m in row['members']}
    requested = wanted | direct
    relation_match_keys = requested | set(areas)
    require(len(requested) <= 10000, 'direct member scope too large')
    for row in scan('r', {int(k[1:]) for k in requested if k[0]=='r'}, set(), 'train'):
        k = key(row)
        if k in requested: store(members, row)
        if row['tags'].get('route') == 'train':
            matches = [dict(m, index=i) for i,m in enumerate(row['members']) if member_key(m) in relation_match_keys]
            if matches:
                store(routes, dict(row, members=matches, fullMemberCount=len(row['members'])))
                require(len(routes) <= 10000, 'train relation scope too large')
    incident = {int(k[1:]) for k in requested if k[0]=='n'}
    way_ids = set(candidate_ids) | {int(k[1:]) for k in requested if k[0]=='w'}
    invalid_ways = []; invalid_locations = []
    refs = set(incident); incidence = {str(n): [] for n in sorted(incident)}
    for row in scan('w', way_ids, incident, None):
        require(all(type(n) is int and n > 0 for n in row['nodes']), 'invalid raw way refs')
        if len(row['nodes']) < 2: invalid_ways.append(row['id'])
        store(ways, dict(row, diagnosticFlags=way_flags(row)))
        refs.update(row['nodes'])
        require(len(refs) <= 200000 and len(ways) <= 10000, 'raw incidence scope too large')
        for i,n in enumerate(row['nodes']):
            if n in incident: incidence[str(n)].append({'way':row['id'],'index':i})
    seen = set()
    for row in scan('n', refs, set(), None):
        k = key(row); n = row['id']
        require(n in refs and n not in seen, 'unexpected/duplicate node')
        seen.add(n)
        location = row.get('location')
        if not (isinstance(location, list) and len(location)==2 and all(isinstance(x,(int,float)) and math.isfinite(x) for x in location)):
            invalid_locations.append(n)
        if n in incident: store(nodes, row)
    present = set(nodes) | set(ways) | set(members) | set(areas)
    missing = sorted((requested | {'w'+str(i) for i in candidate_ids}) - present)
    missing_refs = sorted(refs - seen)
    by_target = {}
    for name,k in targets.items():
        related = {a:row for a,row in areas.items() if any(member_key(m)==k for m in row['members'])}
        related_keys = {k} | set(related) | {member_key(m) for row in related.values() for m in row['members']}
        by_target[name] = {'identity':k,'present':k in present,'directStopAreas':sorted(related),
            'trainRouteMatches':sorted(r for r,row in routes.items() if any(member_key(m) in related_keys for m in row['members'])),
            'duplicateAreaMembers':sorted(a for a,row in related.items() if len({member_key(m) for m in row['members']}) != len(row['members'])),
            'attachmentStatus':'unresolved-diagnostic-only'}
    return {'completeWithinScope':not missing and not missing_refs and not invalid_ways and not invalid_locations, 'targets':by_target,
        'stopAreas':areas,'trainRouteMatches':routes,'directRelationMembers':members,
        'targetAndMemberNodes':nodes,'rawWays':ways,'nodeIncidence':incidence,
        'missingTypedObjects':missing,'missingRawWayNodeRefs':missing_refs,'rawWayNodeRefCount':len(refs),
        'invalidRawWays':sorted(invalid_ways),'invalidNodeLocations':sorted(invalid_locations),
        'limits':['Direct typed stop-area membership only; no recursive expansion.',
                  'Train routes retain only matching member roles/indices, not route geometry or station ownership.',
                  'Every raw way incident to exact target/direct member nodes plus frozen mapped-near and historical way IDs; way-station polygon vertices are not station anchors.',
                  'Other way refs checked for existence, not geometry or topology acceptance. Source extract boundary may omit objects.',
                  'No proximity inference, route/section acceptance, official verification or production change.']}


def reader(path, stats=None):
    import osmium
    def scan(kind, ids, incident, relation_tag):
        entity = {'n':osmium.osm.NODE,'w':osmium.osm.WAY,'r':osmium.osm.RELATION}[kind]
        if kind == 'n' and not ids: return
        stream = osmium.FileProcessor(str(path), entity)
        if kind == 'n': stream = stream.with_filter(osmium.filter.IdFilter(ids))
        scanned = retained = 0
        for obj in stream:
            scanned += 1
            if kind == 'r' and obj.id not in ids and not (
                relation_tag == 'area' and obj.tags.get('public_transport') == 'stop_area' or
                relation_tag == 'train' and obj.tags.get('route') == 'train'): continue
            if kind == 'w':
                refs = [n.ref for n in obj.nodes]
                if obj.id not in ids and not incident.intersection(refs): continue
            row = {'type':kind,'id':obj.id,'version':obj.version,'tags':dict(obj.tags)}
            if kind == 'w': row['nodes'] = refs
            if kind == 'r': row['members'] = [{'type':m.type,'id':m.ref,'role':m.role} for m in obj.members]
            if kind == 'n': row['location'] = [obj.location.lon,obj.location.lat] if obj.location.valid() else None
            retained += 1
            yield row
        if stats is not None:
            stats.append({'entity':kind,'relationScope':relation_tag,'scanned':scanned,'yielded':retained,
                          'idFiltered':kind=='n','completed':True})
    return scan


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('source',type=pathlib.Path); p.add_argument('checksum',type=pathlib.Path)
    p.add_argument('output',type=pathlib.Path); p.add_argument('revision')
    a = p.parse_args()
    require(re.fullmatch('[0-9a-f]{40}', a.revision), 'invalid reviewed revision')
    require(not a.output.exists(), 'output already exists')
    header = lambda path: subprocess.check_output(['osmium','fileinfo','-g','header.option.osmosis_replication_timestamp',str(path)],text=True).strip()
    verify_source(a.source,a.checksum,header)
    stats = []
    result = collect(reader(a.source,stats))
    require(len(stats)==4 and all(x['completed'] for x in stats), 'incomplete raw source scan')
    result['scanPasses'] = stats
    require(digests(a.source)==(MD5,SHA), 'source mutated during scan')
    result.update(status='source-diagnostic-not-accepted',revision=a.revision,baselineBindingSha256=BINDING,
        frozenMappedCandidateWays=NEAR_WAYS,historicalCandidateWayIds=sorted(HISTORICAL_CANDIDATES),
        candidateScope='All #74 mapped segments intersecting +/-0.008 degree station boxes, plus historical edge IDs; not exact selectable candidates or identity evidence.',
        source={'filename':NAME,'url':'https://download.geofabrik.de/asia/'+NAME,'providerMd5':MD5,
                'sha256':SHA,'replicationTimestamp':STAMP,'bytes':a.source.stat().st_size,'license':'ODbL; OpenStreetMap contributors'})
    data = (json.dumps(result,sort_keys=True,separators=(',',':'),allow_nan=False)+'\n').encode()
    require(len(data)+256 <= CAP, 'evidence exceeds 5 MiB cap')
    a.output.mkdir(parents=False)
    (a.output/'source-evidence.json').write_bytes(data)
    (a.output/'SHA256SUMS').write_text(hashlib.sha256(data).hexdigest()+'  source-evidence.json\n',encoding='ascii')
    print('Source diagnostic:',len(data),'bytes; completeWithinScope=',result['completeWithinScope'])


if __name__ == '__main__':
    main()
