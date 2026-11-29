"""Read-only evidence audit for P5-T00 attempt 02; no human acceptance."""
import hashlib
import json
import re
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

from app.persistence.assets import content_hash
from tests.design_baseline_support import pins

ROOT = Path(__file__).resolve().parents[2]
EVIDENCE = ROOT / 'planning/task_reports/P5-T00/evidence-attempt-02'


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def audit():
    original = json.loads((EVIDENCE/'diagnosis-01/preservation.json').read_text())
    immutable = {p: h for p, h in original.items() if p.startswith('planning/task_reports/P5-T00/')
        or p in ('planning/development_lifecycle.json', 'backend/app/algorithms/jps_theta_star.py')}
    assert all(digest(ROOT/p) == h for p, h in immutable.items())
    old_baselines = subprocess.check_output(['git', 'diff', '--name-only', '--',
        'backend/tests/fixtures/design_baselines'], cwd=ROOT, text=True)
    assert not old_baselines.strip(), old_baselines
    assert json.loads((ROOT/'backend/tests/fixtures/design_baselines/db-pipeline-5/pins.json').read_text()) == pins()
    run = EVIDENCE/'native-final/run-05'
    result = json.loads((run/'result.json').read_text())
    files = {'NATIVE_STEP': 'export.step', 'NATIVE_PREVIEW': 'preview.glb',
        'NATIVE_VERIFICATION': 'verification.json', 'CAD_ASSEMBLY': 'source-assembly.json'}
    assert all(digest(run/name) == result['hashes'][kind] for kind, name in files.items())
    metadata = json.loads((run/'verification.json').read_text())
    a = json.loads((run/'revision-a.json').read_text())
    b = json.loads((run/'revision-b.json').read_text())
    assembly = json.loads((run/'source-assembly.json').read_text())
    assert metadata['pdm_sha256'] == content_hash(a['pdm']) != content_hash(b['pdm'])
    assert metadata['assembly_sha256'] == content_hash(assembly)
    assert metadata['revision_id'] == a['revision_id'] != b['revision_id']
    exported, reopened = metadata['export'], metadata['reopen']
    assert exported['valid'] and reopened['valid'] and reopened['units'] == 'mm'
    assert exported['pid'] != reopened['pid']
    assert exported['solid_count'] == reopened['solid_count'] == len(assembly['instances']) == 896
    mapping = {i['feature_id']: i for i in assembly['instances']}
    before = {i['feature_id']: i for i in exported['instances']}
    assert {i['feature_id'] for i in reopened['occurrences']} == set(mapping)
    bound_errors, volume_errors = [], []
    for occurrence in reopened['occurrences']:
        prior = before[occurrence['feature_id']]
        assert occurrence['valid'] and occurrence['solid_count'] == 1
        assert mapping[occurrence['feature_id']]['object_id'] in occurrence['parents']
        errors = [abs(x-y) for x, y in zip(prior['bounds_mm'], occurrence['bounds_mm'])]
        delta = abs(prior['volume_mm3']-occurrence['volume_mm3'])
        assert max(errors) <= metadata['tolerance']['bounds_mm']
        assert delta <= max(metadata['tolerance']['volume_floor_mm3'],
            prior['volume_mm3']*metadata['tolerance']['volume_relative'])
        bound_errors += errors
        volume_errors.append(delta/prior['volume_mm3'])
    for artifact in a['artifacts']:
        assert artifact['sha256'] == result['original_hashes'][artifact['type']]
    reference = json.loads((EVIDENCE/'reference-final/result.json').read_text())
    assert reference['export']['valid'] and reference['reopen']['valid']
    assert reference['reopen']['solid_count'] == 42
    report = (ROOT/'planning/task_reports/P5-T00/attempt-02.md').read_text()
    blocks = re.findall(r'```orchestrator-result\n(.*?)\n```', report, re.S)
    assert len(blocks) == 1
    machine = json.loads(blocks[0])
    assert machine['task_id'] == 'P5-T00' and machine['attempt'] == 2
    assert [x['index'] for x in machine['acceptance_criteria']] == list(range(1, 16))
    assert {x['id'] for x in machine['verification_profiles']} == {
        'backend_unit','native_cad','document_review','contract','postgres_isolated','security','frontend_unit'}
    assert re.findall(r'^## (.*)$', report, re.M) == [
        'Task information','Execution summary','Implementation details','Files modified',
        'Acceptance criteria and results','Commands executed','Test and build results',
        'Verification profiles executed','Problems encountered','Remaining work',
        'Recommendations','Final execution assessment','Git branch and commit information','Uncommitted changes']
    for match in re.findall(r'\]\(([^)]+)\)', report):
        if not match.startswith(('https:', 'http:')):
            assert (ROOT/'planning/task_reports/P5-T00'/match).resolve().exists(), match
    return dict(status='PASS', immutable_files=len(immutable),
        attempt01_sha256=digest(ROOT/'planning/task_reports/P5-T00/attempt-01.md'),
        old_tracked_baselines_unchanged=True, new_version_pins_match=True,
        artifact_hashes_verified=files, solids=896,
        maximum_named_bounds_error_mm=max(bound_errors),
        maximum_named_relative_volume_error=max(volume_errors),
        fresh_reference_solids=42, human_acceptance='PENDING',
        interpreter=sys.executable, cwd=str(Path.cwd()))


if __name__ == '__main__':
    result = audit()
    names = ('diagnosis', 'repair-unit', 'unit', 'backend', 'physical-final',
        'postgres', 'reference', 'declared-floor', 'frontend', 'stage-final',
        'cache-postgres', 'cache-final', 'historical-final')
    junit = EVIDENCE/'junit'
    summaries = {}
    roots, payloads = {}, {}
    for name in names:
        source = Path('/tmp')/('panelflow-p5-attempt02-'+name+'.xml')
        payload = source.read_bytes()
        payloads[source.name] = payload
        root = ET.fromstring(payload)
        roots[name] = root
        suites = [root] if root.tag == 'testsuite' else list(root.iter('testsuite'))
        summaries[name] = {key: sum(float(s.get(key, 0)) for s in suites)
            for key in ('tests', 'failures', 'errors', 'skipped', 'time')}
    result['junit_summaries'] = summaries
    final = {}
    for name in ('physical-final', 'stage-final', 'cache-postgres', 'cache-final', 'postgres',
                 'reference', 'declared-floor', 'historical-final'):
        for case in roots[name].iter('testcase'):
            key = (case.get('classname'), case.get('name'))
            final[key] = not any(case.find(k) is not None for k in ('failure', 'error', 'skipped'))
    failed = {(case.get('classname'), case.get('name'))
        for name in ('backend','physical-final','cache-postgres') for case in roots[name].iter('testcase')
        if case.find('failure') is not None or case.find('error') is not None}
    assert all(final.get(key) is True for key in failed), sorted(key for key in failed if not final.get(key))
    assert all(final.values()), sorted(key for key, passed in final.items() if not passed)
    result['development_failures_resolved'] = len(failed)
    result['final_backend_unique_passed'] = len(final)
    junit.mkdir(exist_ok=False)
    for name, payload in payloads.items():
        with (junit/name).open('xb') as stream:
            stream.write(payload)
    target = EVIDENCE/'document-review-final.json'
    with target.open('x') as stream:
        json.dump(result, stream, indent=2)
    print(json.dumps(result, indent=2))
