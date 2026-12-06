"""Read-only test diagnostics and attempt preservation; no runtime behavior switch."""
import cProfile
import hashlib
import json
import os
from pathlib import Path
import pstats
import subprocess
import sys
import time
from datetime import datetime, timezone

import pytest

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / 'planning/task_reports/P5-T11/evidence-attempt-02'


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_call(item):
    profiler = cProfile.Profile() if os.environ.get('PANEL_PROFILE_RECOMPUTE') == '1' else None
    if profiler:
        profiler.enable()
    try:
        yield
    finally:
        if profiler:
            profiler.disable()
            with (OUT/(item.name+'.profile.txt')).open('x') as stream:
                pstats.Stats(profiler, stream=stream).sort_stats('cumulative').print_stats(70)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    outcome = yield
    report = outcome.get_result()
    if report.when != 'call' or not call.excinfo:
        return
    for entry in call.excinfo.traceback:
        values = entry.frame.f_locals
        if 'incremental' in values and hasattr(values['incremental'], 'records'):
            data = {k: [r.model_dump(mode='json') for r in values[k].records]
                    for k in ('first', 'incremental', 'full') if k in values}
            data['nodeid'] = item.nodeid
            path=OUT/'cache-reproduction-records.json'
            if path.exists():path=OUT/('cache-failure-'+str(time.monotonic_ns())+'.json')
            with path.open('x') as stream:json.dump(data,stream,indent=2)


def pytest_sessionfinish(session, exitstatus):
    """Capture pytest's own status independently of a long-lived CLI monitor."""
    path=os.environ.get('PANEL_QUALIFICATION_EXIT_FILE')
    if path:
        with Path(path).open('x') as stream:json.dump(dict(exit_status=int(exitstatus),
            completed_utc=datetime.now(timezone.utc).isoformat(),pid=os.getpid()),stream,indent=2)


def inventory():
    OUT.mkdir(parents=True, exist_ok=False)
    preserved = [p for p in (ROOT/'planning/task_reports/P5-T11').rglob('*')
                 if p.is_file() and OUT not in p.parents and 'attempt-02' not in p.name]
    preserved += [p for p in (ROOT/'backend/tests/fixtures/design_baselines').rglob('*') if p.is_file()]
    (OUT/'preservation.json').write_text(json.dumps({str(p.relative_to(ROOT)): digest(p)
                                                  for p in preserved}, indent=2))
    excluded = {'.git', '.venv', 'node_modules', 'target', 'dist', '__pycache__',
                '.aws', '.pytest_cache', 'playwright-report', 'test-results'}
    paths = sorted(str(p.relative_to(ROOT)) for p in ROOT.rglob('*')
                   if p.is_file() and not excluded.intersection(p.relative_to(ROOT).parts))
    (OUT/'repository-files.json').write_text(json.dumps(paths, indent=2))
    from tests.design_baseline_support import pins, VERSION_FIXTURES
    current, frozen = pins(), json.loads((VERSION_FIXTURES/'pins.json').read_text())
    changes = {}
    for name, value in current['input_and_source_sha256'].items():
        old = frozen['input_and_source_sha256'].get(name)
        if old != value:
            data = (ROOT/'backend'/name).read_bytes()
            history = subprocess.check_output(['git', 'log', '-5', '--format=%h %s', '--', 'backend/'+name], cwd=ROOT, text=True)
            head = subprocess.check_output(['git', 'show', 'HEAD:backend/'+name], cwd=ROOT)
            changes[name] = dict(current=value, frozen=old, head_sha256=hashlib.sha256(head).hexdigest(),
                                 crlf=data.count(b'\r\n'), utf8_roundtrip=data.decode('utf8').encode('utf8') == data,
                                 history=history.splitlines())
    (OUT/'source-before.json').write_text(json.dumps(dict(pins=current, mismatches=changes), indent=2))
    print(json.dumps(dict(preserved_files=len(preserved), repository_files=len(paths), mismatches=changes), indent=2))


def enclosure():
    from app.services.orchestrator import DesignOrchestrator
    engine = DesignOrchestrator()
    physical = engine._physical_design
    cases = []
    def inspect(cem, components, nets, cabinet, heat):
        row = dict(id=cabinet.id, dimensions=[cabinet.width,cabinet.height,cabinet.depth],
                   plate=[cabinet.mounting_plate_width,cabinet.mounting_plate_height], heat_w=heat,
                   volume_l=cabinet.width*cabinet.height*cabinet.depth/1e6)
        cases.append(row)
        try:
            result = physical(cem, components, nets, cabinet, heat)
            pdm, violations = result
            row.update(result='PASS', violations=len(violations), components=len(pdm.components))
            return result
        except Exception as exc:
            row.update(result='FAIL', code=getattr(exc,'code',type(exc).__name__), details=getattr(exc,'details',{}))
            raise
    engine._physical_design = inspect
    result = engine.generate_design('STRICT-DB', {'num_feeders':12}, persist_requirements=False)
    data = dict(selected=result['pdm']['enclosure_id'], candidates=cases)
    (OUT/'enclosure-before.json').write_text(json.dumps(data, indent=2))
    print(json.dumps(data, indent=2))


def schema_profile():
    from tests.test_electrical_stages import supplied
    from tests.test_stage_cache import pins
    from tests.design_baseline_support import CASES
    from app.services.stages.cache import make_signature
    req, _ = supplied(CASES['feasible'][0])
    profiler = cProfile.Profile()
    started = time.perf_counter()
    profiler.enable()
    for _ in range(10):
        make_signature('requirements', req, pins(), context=req.context)
    profiler.disable()
    print('TEN_SIGNATURES_SECONDS', time.perf_counter()-started)
    with (OUT/'signature-before.txt').open('w') as stream:
        pstats.Stats(profiler, stream=stream).sort_stats('cumulative').print_stats(25)


def route_profile():
    from app.services.orchestrator import DesignOrchestrator
    from app.persistence.assets import content_hash
    phase = sys.argv[2]
    profiler = cProfile.Profile()
    started = time.perf_counter()
    profiler.enable()
    result = DesignOrchestrator().generate_design('P5-T11-PERFORMANCE', {'num_feeders':5}, persist_requirements=False)
    profiler.disable()
    summary = dict(seconds=time.perf_counter()-started, hashes={k:content_hash(v) for k,v in result.items()})
    (OUT/('routing-'+phase+'.json')).write_text(json.dumps(summary, indent=2))
    with (OUT/('routing-'+phase+'.txt')).open('x') as stream:
        pstats.Stats(profiler, stream=stream).sort_stats('cumulative').print_stats(45)
    print(json.dumps(summary))


def verify():
    """Retain timestamps/exit status while running the existing module command."""
    label, module, *args = sys.argv[2:]
    metadata = OUT/(label+'-execution.json')
    record = dict(command=[sys.executable, '-m', module, *args], cwd=str(Path.cwd()),
                  executable=sys.executable, prefix=sys.prefix,
                  started_utc=datetime.now(timezone.utc).isoformat(),
                  environment={key:os.environ[key] for key in (
                      'PANEL_RUN_POSTGRES_TESTS','PANEL_NATIVE_RUNTIME','PANEL_CAD_REFERENCE_RUNTIME',
                      'PANEL_NATIVE_QUALIFICATION_DIR','PANEL_DRAWING_EVIDENCE','PANEL_DRAWING_BOARD_EVIDENCE',
                      'PANEL_STEP_COMPLETION_EVIDENCE','PANEL_CAD_REFERENCE_EVIDENCE',
                      'PANEL_PHASE5_ACCEPTANCE_EVIDENCE','PANEL_PACKAGED_SIDECAR','PANEL_SIDECAR_EVIDENCE',
                      'PANEL_QUALIFICATION_EXIT_FILE')
                      if key in os.environ},
                  database_configuration_present=bool(os.environ.get('DATABASE_URL') or os.environ.get('PANEL_DATABASE_URL')))
    with metadata.open('x') as stream:json.dump(record,stream,indent=2)
    process = subprocess.Popen(record['command'])
    record.update(child_pid=process.pid,monitor_pid=os.getpid())
    metadata.write_text(json.dumps(record,indent=2))
    code = process.wait()
    record.update(ended_utc=datetime.now(timezone.utc).isoformat(),exit_status=code)
    metadata.write_text(json.dumps(record,indent=2))
    raise SystemExit(code)


def package_audit():
    from PyInstaller.archive.readers import CArchiveReader
    staged = Path('/tmp/panelflow-p5-t11-dist/panel-backend')
    embedded = Path('/tmp/panelflow-p5-t11-appimage-extracted/squashfs-root/usr/bin/panel-backend')
    values = []
    for path in (staged, embedded):
        archive = CArchiveReader(str(path))
        payload = path.read_bytes()[archive._start_offset:archive._end_offset]
        dynamic = subprocess.check_output(['readelf','-d',str(path)],text=True)
        values.append(dict(path=str(path),sha256=digest(path),bytes=path.stat().st_size,
            mode=oct(path.stat().st_mode&0o777),archive_sha256=hashlib.sha256(payload).hexdigest(),
            archive_bytes=len(payload),archive_entries=len(archive.toc),
            dynamic_search_path=[line.strip() for line in dynamic.splitlines() if 'RPATH' in line or 'RUNPATH' in line]))
    assert values[0]['archive_sha256']==values[1]['archive_sha256']
    result = dict(status='PASS',executables=values,
        note='linuxdeploy changes the ELF search path; compare the full packaged Python archive, not whole-file equality.',
        clean_install='NOT_RUN',installed_upgrade='NOT_RUN',hardware_webgl='NOT_RUN')
    with (OUT/'appimage-integrity.json').open('x') as stream:json.dump(result,stream,indent=2)
    print(json.dumps(result,indent=2))


def provenance_audit():
    initial=json.loads((OUT/'source-before.json').read_text())
    rows=[]
    for name,old in initial['mismatches'].items():
        path=ROOT/'backend'/name
        raw=path.read_bytes()
        independent=subprocess.check_output(['sha256sum',str(path)],text=True).split()[0]
        historical=subprocess.check_output(['git','show','38ca641:backend/'+name],cwd=ROOT)
        head=subprocess.check_output(['git','show','HEAD:backend/'+name],cwd=ROOT)
        assert independent==digest(path)==old['current']==hashlib.sha256(head).hexdigest()
        assert hashlib.sha256(historical).hexdigest()==old['frozen']
        rows.append(dict(path=name,current_sha256=independent,historical_sha256=old['frozen'],
            matches_HEAD=True,matches_historical_blob=True,crlf_pairs=raw.count(bytes([13,10])),
            utf8_roundtrip=raw.decode('utf8').encode('utf8')==raw,
            committed_history=old['history']))
    with (OUT/'source-independent.json').open('x') as stream:json.dump(rows,stream,indent=2)
    print(json.dumps(rows,indent=2))


def lifecycle_summary():
    values=[]
    final=len(sys.argv)>2 and sys.argv[2]=='final'
    folders=('browser-before','browser-first-fixed','browser-cancel-fixed','browser-final')
    if final:folders+=('browser-hardware-final',)
    for folder in folders:
        records=[json.loads(line) for line in (OUT/folder/'execution.jsonl').read_text().splitlines()]
        parents={}
        for r in records:
            if r.get('event')=='job' and not r.get('parent_job_id'):
                parents.setdefault(r['job_id'],[]).append(r)
        jobs=[]
        for key,spans in parents.items():
            starts=[r['time'] for r in spans if r['status']=='started']
            ends=[r for r in spans if r['status']!='started']
            children=[r for r in records if r.get('parent_job_id')==key and r.get('event')=='job' and r.get('status')!='started']
            jobs.append(dict(job_id=key,started_utc=datetime.fromtimestamp(min(starts),timezone.utc).isoformat(),
                ended_utc=datetime.fromtimestamp(ends[-1]['time'],timezone.utc).isoformat() if ends else None,
                trace_outcome=ends[-1]['status'] if ends else None,elapsed_ms=ends[-1].get('elapsed_ms') if ends else None,
                stages=[{k:r[k] for k in ('stage_id','status','elapsed_ms','code') if k in r} for r in children]))
        values.append(dict(run=folder,jobs=jobs,maximum_request_ms=max(
            r.get('elapsed_ms',0) for r in records if r.get('event')=='request')))
    result=dict(note='A cancelled job has a failed execution span; its persisted CANCELLED state is separately asserted by the browser test.',runs=values)
    filename='browser-lifecycle-final-summary.json' if final else 'browser-lifecycle-summary.json'
    with (OUT/filename).open('x') as stream:json.dump(result,stream,indent=2)
    print('Retained lifecycle timestamps, terminal trace spans and child-stage durations for',len(values),'runs')


def verification_summary():
    from xml.etree import ElementTree as ET
    label=sys.argv[2] if len(sys.argv)>2 else 'full-postgres'
    suite=ET.parse(OUT/(label+'.xml')).getroot().find('testsuite')
    cases=list(suite.iter('testcase'))
    def counts(rows):
        rows=list(rows)
        return dict(total=len(rows),failed=sum(r.find('failure') is not None for r in rows),
            errors=sum(r.find('error') is not None for r in rows),
            skipped=sum(r.find('skipped') is not None for r in rows))
    modules=('test_native_cad','test_native_step_completion','test_cad_reference','test_drawings','test_phase5_cad_acceptance')
    result=dict(full_suite=suite.attrib,database_cases=counts(r for r in cases if any(
        p.attrib=={'name':'panelflow_postgres','value':'true'} for p in r.findall('properties/property'))),
        native_related_cases=counts(r for r in cases if r.get('classname','').split('.')[-1] in modules),
        modules={m:counts(r for r in cases if r.get('classname','').split('.')[-1]==m) for m in modules+(
            'test_stage_cache','test_source_provenance','test_phase5_recompute_regression','test_packaged_sidecar')},
        skips=[dict(nodeid=r.get('classname')+'::'+r.get('name'),reason=r.find('skipped').get('message'))
            for r in cases if r.find('skipped') is not None])
    name='verification-summary.json' if label=='full-postgres' else label+'-summary.json'
    with (OUT/name).open('x') as stream:json.dump(result,stream,indent=2)
    print(json.dumps(result,indent=2))


def browser_summary():
    import base64,io,zipfile
    results=[]
    for folder in ('browser-final-report','browser-hardware-final-report'):
        raw=(OUT/folder/'index.html').read_text().split(
            '<template id="playwrightReportBase64">data:application/zip;base64,',1)[1].split('</template>',1)[0]
        archive=zipfile.ZipFile(io.BytesIO(base64.b64decode(raw)))
        report=json.loads(archive.read('report.json'))
        tests=[]
        for name in archive.namelist():
            if name=='report.json':continue
            for case in json.loads(archive.read(name))['tests']:
                for run in case['results']:
                    tests.append(dict(title=case['title'],outcome=case['outcome'],start=run['startTime'],
                        duration_ms=run['duration'],retry=run['retry'],
                        renderer=[json.loads(a['body']) for a in run['attachments']
                            if a['name']=='hardware-renderer']))
        results.append(dict(report=folder,start_time_ms=report['startTime'],duration_ms=report['duration'],
            stats=report['stats'],errors=report['errors'],tests=tests))
    with (OUT/'browser-verification-summary.json').open('x') as stream:json.dump(results,stream,indent=2)
    print('Retained complete browser statistics, per-test timestamps and actual GPU renderer attachments')


def seal():
    preserved=json.loads((OUT/'preservation.json').read_text())
    drift=[name for name,sha in preserved.items() if digest(ROOT/name)!=sha]
    assert not drift,drift
    changed=subprocess.check_output(['git','diff','--name-only','-z','HEAD'],cwd=ROOT).decode().split(chr(0))
    untracked=subprocess.check_output(['git','ls-files','--others','--exclude-standard','-z'],cwd=ROOT).decode().split(chr(0))
    sources=sorted(set(p for p in changed+untracked if p and (ROOT/p).is_file()))
    patch=subprocess.check_output(['git','diff','--binary','HEAD'],cwd=ROOT)
    for name in untracked:
        if name and (ROOT/name).is_file():
            diff=subprocess.run(['git','diff','--no-index','--binary','--','/dev/null',name],cwd=ROOT,capture_output=True)
            assert diff.returncode in (0,1)
            patch+=diff.stdout
    with (OUT/'working-tree.patch').open('xb') as stream:stream.write(patch)
    paths=[p for p in OUT.rglob('*') if p.is_file()]
    paths += [ROOT/name for name in sources]
    paths += [ROOT/'planning/task_reports/P5-T11'/name for name in ('attempt-02.md','diagnostic-attempt-02.md')]
    result=dict(sealed_utc=datetime.now(timezone.utc).isoformat(),historical_files_verified=len(preserved),
        historical_drift=drift,git_head=subprocess.check_output(['git','rev-parse','HEAD'],cwd=ROOT,text=True).strip(),
        human_acceptance='PENDING',files={str(p.relative_to(ROOT)):digest(p) for p in sorted(set(paths))})
    with (OUT/'final-evidence-index.json').open('x') as stream:json.dump(result,stream,indent=2)
    print('Sealed',len(result['files']),'files; preserved',len(preserved),'historical files; no automatic acceptance.')


if __name__ == '__main__':
    {'inventory':inventory, 'enclosure':enclosure, 'schema-profile':schema_profile,
     'route-profile':route_profile, 'verify':verify, 'package-audit':package_audit,
     'provenance-audit':provenance_audit, 'lifecycle-summary':lifecycle_summary,
     'verification-summary':verification_summary,'browser-summary':browser_summary,'seal':seal}[sys.argv[1]]()
