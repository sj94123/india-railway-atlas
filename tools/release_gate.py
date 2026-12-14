"""Offline v2 release candidate verification; never publishes or changes a ref."""
import hashlib
import json
import math
import re
import stat
import subprocess
import tempfile
import zipfile
from pathlib import Path

CAP = 200 * 1024**2
REPO = 'sj94123/india-railway-atlas'
CANDIDATE = '49ad193e11c2a82efcd842cd0972e46a1aed8153'
BASELINE = '7a6e8504d40702ac2afa7b52cb787f3681dac608'
BRANCH = 'dev-raw-stop-incidence'
WORKFLOW = 449696118
# Historical sample identities only, not current station ownership or distances.
FRESH_PAIRS = [["INDB","DWX","560706957","664210317"],["DWX","UJN","664210317","664194936"],["DWX","MKC","664210317","664256999"],["RTM","NAD","747164567","osm-way-1363299986"],["BPL","BSL","12088458538","2669107246"],["NDLS","GZB","6131069513","6354716753"],["NDLS","MMCT","6131069513","2630075008"],["NZM","CSMT","1988585233","12176277888"],["HWH","GHY","3321321335","2669094329"],["BRC","ST","2669085037","414782961"],["ST","BVI","414782961","3347009325"],["JL","NK","606355995","794350354"]]
ROOT_FILES = {'candidate-binding.json', 'provider.md5', 'filter-evidence.json',
              'source-validation.json', 'coverage.json', 'raw-stop-incidence.json'}
SNAPSHOT = re.compile(r'snapshot/(?:manifest|stations|station-audit|way-audit|overview|[0-9]+_[0-9]+)\.json')
SHA = re.compile(r'[0-9a-f]{64}')


def require(ok, message):
    if not ok:
        raise ValueError(message)


def digest(path):
    with Path(path).open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def read(path):
    def unique(pairs):
        obj = {}
        for k, v in pairs:
            require(k not in obj, 'duplicate JSON key')
            obj[k] = v
        return obj
    return json.loads(Path(path).read_text(encoding='utf-8'), object_pairs_hook=unique,
                      parse_constant=lambda x: require(False, 'nonfinite JSON'))


def checked_json(path, expected):
    require(isinstance(expected, str) and SHA.fullmatch(expected) and digest(path) == expected,
            'reviewed JSON digest mismatch')
    return read(path)


def check_provenance(run, jobs, artifact, *, run_id, artifact_id, archive_sha):
    # Inputs must be independently captured GitHub API metadata, not bundle claims.
    require(run['id'] == run_id and run['workflow_id'] == WORKFLOW
            and run['head_sha'] == CANDIDATE and run['head_branch'] == BRANCH
            and run['event'] == 'workflow_dispatch' and run['status'] == 'completed'
            and run['conclusion'] == 'success' and run['repository']['full_name'] == REPO
            and run['head_repository']['full_name'] == REPO, 'wrong stage run')
    stage = [j for j in jobs if j['name'] == 'stage']
    require(len(stage) == 1 and stage[0]['run_id'] == run_id
            and stage[0]['run_attempt'] == run['run_attempt']
            and stage[0]['head_sha'] == CANDIDATE and stage[0]['status'] == 'completed'
            and stage[0]['conclusion'] == 'success', 'successful exact stage job required')
    require(artifact['id'] == artifact_id and artifact['name'] == 'railway-v2-staged-not-accepted'
            and artifact['expired'] is False and artifact['workflow_run']['id'] == run_id
            and artifact['workflow_run']['head_sha'] == CANDIDATE
            and artifact['digest'] == 'sha256:' + archive_sha
            and 0 < artifact['size_in_bytes'] <= CAP, 'wrong or unverified archive metadata')


def unpack(archive, target, expected_sha, cap=CAP):
    archive, target = Path(archive), Path(target)
    require(archive.is_file() and not archive.is_symlink() and 0 < archive.stat().st_size <= cap,
            'archive size/type rejected')
    require(SHA.fullmatch(expected_sha) and digest(archive) == expected_sha, 'archive digest mismatch')
    require(not target.exists() and not target.is_symlink(), 'fresh extraction destination required')
    with zipfile.ZipFile(archive) as z:
        seen, files, total = set(), [], 0
        for member in z.infolist():
            name = member.orig_filename
            require(name == member.filename and name not in seen, 'duplicate or truncated ZIP path')
            seen.add(name)
            mode = stat.S_IFMT(member.external_attr >> 16)
            if name == 'snapshot/':
                require(member.is_dir() and mode in (0, stat.S_IFDIR) and member.file_size == 0,
                        'invalid ZIP directory')
                continue
            require(name in ROOT_FILES or SNAPSHOT.fullmatch(name), 'unexpected ZIP path')
            require(not member.is_dir() and mode in (0, stat.S_IFREG) and not member.flag_bits & 1,
                    'nonregular or encrypted ZIP entry')
            total += member.file_size
            require(total <= cap, 'expanded archive exceeds cap')
            files.append(member)
        require(ROOT_FILES <= seen and 'snapshot/manifest.json' in seen, 'incomplete archive')
        target.mkdir(mode=0o700)
        (target / 'snapshot').mkdir()
        actual = 0
        for member in files:
            count = 0
            with z.open(member) as src, (target / member.filename).open('xb') as dst:
                while chunk := src.read(1024**2):
                    count += len(chunk)
                    actual += len(chunk)
                    require(count <= member.file_size and actual <= cap, 'expanded ZIP size mismatch')
                    dst.write(chunk)
            require(count == member.file_size, 'truncated ZIP entry')
    require(digest(archive) == expected_sha, 'archive changed during extraction')


def check_report(report, policy, binding, binding_sha, engine_sha):
    require(report['schemaVersion'] == 1 and policy['schemaVersion'] == 1
            and policy['candidateCommit'] == report['candidateCommit'] == CANDIDATE
            and report['bindingSha256'] == binding_sha and report['engineSha256'] == engine_sha
            and report['sourceSha256'] == binding['source']['sha256'], 'report provenance mismatch')
    denom = report['stationDenominator']
    counts = report['coverage']
    require(type(denom) is int and denom > 0 and set(counts) == {'resolved','unresolved','noClaim','networkBlocked'}
            and all(type(v) is int and v >= 0 for v in counts.values()) and sum(counts.values()) == denom,
            'invalid coverage accounting')
    minimum = policy['minimumResolved']
    require(type(minimum) is int and 0 < minimum <= counts['resolved'], 'insufficient automatic coverage')
    successes = report['automaticDirectionalSuccesses']
    minimum_routes = policy['minimumAutomaticDirectionalSuccesses']
    require(type(successes) is int and type(minimum_routes) is int and 0 < minimum_routes <= successes,
            'no accepted automatic route evidence')
    # Independently reviewed named oracle IDs; not just a smoke-test success bit.
    for field in ('routeOracle','sectionOracle','trackLifecycleOracle','uiOracle'):
        expected = policy[field]
        actual = report[field]
        require(type(expected) is list and expected and len(set(expected)) == len(expected)
                and set(actual) == set(expected) and all(actual[k] == 'pass' for k in expected),
                'missing or failing reviewed oracle: ' + field)
    require({'search-select-positive','search-select-unresolved'} <= set(policy['uiOracle']),
            'both actual UI flows required')


def check_fresh_report(raw, reviewed, binding):
    """Cross-check retained machine output; this is not an oracle verdict producer."""
    require(raw['status'] == 'review-required-not-accepted'
            and raw['candidateCommit'] == reviewed['candidateCommit'] == CANDIDATE
            and raw['source'] == binding['source']
            and raw['bindingSha256'] == reviewed['bindingSha256']
            and raw['engineSha256'] == reviewed['engineSha256']
            and raw['stationDenominator'] == reviewed['stationDenominator']
            and raw['coverage'] == reviewed['coverage'], 'fresh machine report mismatch')
    pairs = raw['pairs']
    require(type(pairs) is list and len(pairs) == len(FRESH_PAIRS),
            'incomplete historical comparison sample')
    successes = 0
    for row, expected in zip(pairs, FRESH_PAIRS):
        require([row['a'], row['b'], *row['stationIds']] == expected,
                'wrong or reordered historical sample identity')
        if 'automatic' not in row:
            require(row.get('status') in ('historical-identity-missing', 'historical-identity-changed'),
                    'missing directional results')
            continue
        directions = row['automatic']
        require(type(directions) is list and len(directions) == 2, 'both directions required')
        for result in directions:
            require(type(result['status']) is str and bool(result['status']), 'invalid route status')
            if result['status'] == 'ok':
                km, loaded, points = result['km'], result['loaded'], result['pointCount']
                require(type(km) in (int, float) and math.isfinite(km) and km > 0
                        and type(loaded) is int and 0 < loaded <= 48
                        and type(points) is int and points > 1, 'invalid automatic route evidence')
                successes += 1
    require(type(raw['automaticDirectionalSuccesses']) is int
            and raw['automaticDirectionalSuccesses'] == successes
            and reviewed['automaticDirectionalSuccesses'] == successes,
            'automatic route count not supported by directional samples')
    return successes


def check_transform(staged, proposed, binding, post_manifest_sha):
    staged, proposed = Path(staged), Path(proposed)
    original = read(staged / 'manifest.json')
    require(original.get('prototype') is True and original.get('fixture') is False
            and original.get('topologySchemaVersion') == 2, 'not a real isolated v2 snapshot')
    expected = {k[9:]: v['sha256'] for k, v in binding['files'].items() if k.startswith('snapshot/')}
    require(proposed.is_dir() and not proposed.is_symlink(), 'invalid release directory')
    paths = list(proposed.iterdir())
    require(all(p.is_file() and not p.is_symlink() for p in paths)
            and {p.name for p in paths} == set(expected), 'release inventory mismatch')
    for name, sha in expected.items():
        require(digest(staged / name) == sha, 'staged snapshot changed')
        if name != 'manifest.json':
            require(digest(proposed / name) == sha, 'unexpected released snapshot change')
    original['prototype'] = False
    actual = checked_json(proposed / 'manifest.json', post_manifest_sha)
    canonical = lambda value: json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False)
    require(canonical(actual) == canonical(original),
            'only reviewed prototype flag may change')
    return original


def verify_release(bundle, proposed, report_path, policy_path, review_path, review_sha,
                   *, engine_path, filtered_input, baseline, fresh_report_path):
    """Require a separately reviewed digest; do not infer approval from CI success."""
    from stage_candidate import verify_bundle
    from topology_snapshot import validate
    review = checked_json(review_path, review_sha)
    require(review['status'] == 'approved-v2-transform' and review['candidateCommit'] == CANDIDATE,
            'explicit exact review required')
    binding = verify_bundle(bundle, review['bindingSha256'], revision=CANDIDATE,
                            baseline_revision=BASELINE)
    manifest = read(Path(bundle) / 'snapshot/manifest.json')
    report = checked_json(report_path, review['reportSha256'])
    policy = checked_json(policy_path, review['policySha256'])
    require(report['stationDenominator'] == manifest['stations'], 'actual station denominator mismatch')
    require(digest(engine_path) == review['engineSha256'], 'engine digest mismatch')
    check_report(report, policy, binding, review['bindingSha256'], review['engineSha256'])
    raw = checked_json(fresh_report_path, review['freshReportSha256'])
    check_fresh_report(raw, report, binding)
    validate(Path(bundle) / 'snapshot', allow_prototype=True, filtered_input=filtered_input,
             baseline=baseline, baseline_commit=BASELINE)
    return check_transform(Path(bundle) / 'snapshot', proposed, binding, review['postManifestSha256'])


def check_ref_lease(refs, main_sha):
    require(re.fullmatch(r'[0-9a-f]{40}', main_sha) and refs == {
        'refs/heads/main': main_sha, 'refs/heads/' + BRANCH: CANDIDATE},
        'stale remote release lease; stop and review')


def remote_refs():
    data = subprocess.check_output(['git', 'ls-remote', '--refs',
        'https://github.com/' + REPO + '.git', 'refs/heads/main', 'refs/heads/' + BRANCH],
        text=True, timeout=30)
    return {ref: sha for sha, ref in (line.split() for line in data.splitlines())}


def verify_archive_release(archive, proposed, report_path, policy_path, review_path, review_sha,
                           *, run, jobs, artifact, engine_path, filtered_input, baseline, fresh_report_path):
    """Check trusted API evidence, archive and reviewed release; no writes except temp extraction."""
    review = checked_json(review_path, review_sha)
    check_ref_lease(remote_refs(), review['latestMain'])
    sha = review['archiveSha256']
    require(isinstance(sha, str) and SHA.fullmatch(sha), 'invalid reviewed archive digest')
    check_provenance(run, jobs, artifact, run_id=review['stageRunId'],
                     artifact_id=review['artifactId'], archive_sha=sha)
    with tempfile.TemporaryDirectory(prefix='atlas-release-') as tmp:
        bundle = Path(tmp) / 'bundle'
        unpack(archive, bundle, sha)
        result = verify_release(bundle, proposed, report_path, policy_path, review_path, review_sha,
                                engine_path=engine_path, filtered_input=filtered_input, baseline=baseline,
                                fresh_report_path=fresh_report_path)
    check_ref_lease(remote_refs(), review['latestMain'])
    return result  # Not a ref update lease; publisher must still use an atomic expected-head operation.
