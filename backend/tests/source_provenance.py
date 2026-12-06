"""Versioned source revisions alongside immutable engineering observations.

The original engine-5 pins describe the P5-T00 capture. Later publication/UI
work and behavior-preserving optimizations need their own source attestation;
they never authorize replacing the original geometry/artifact observations.
"""
import hashlib
import json

from tests.design_baseline_support import BACKEND, FIXTURES, pins

PARENT = FIXTURES / 'db-pipeline-5/pins.json'
PARENT_SHA256 = '23c52ebda38ce084cf12c0f150483f628c623b5df55897d1257f9519c6415c78'
PREVIOUS = FIXTURES / 'source-revisions/p5-t11-02.json'
PREVIOUS_SHA256 = 'ff845ae64cfa4bbd33dbab978f1f15a1c6364b66f834327aba08f86e3d10cf69'
PART2A = FIXTURES / 'source-revisions/p5-t11-part2a.json'
PART2A_SHA256 = 'ff9abd783288f2db365bc430bbd5a91e3e1f9130a3b15e441c0291585058b0e6'
PART2B = FIXTURES / 'source-revisions/p5-t11-part2b-native.json'
PART2B_SHA256 = '732c04b5d4a0f7e908f09c991cd07e3f6ddeb92673ce62722497aedcb76ae931'
CURRENT = FIXTURES / 'source-revisions/p5-t11-part2c-lifecycle.json'


def current_source_pins():
    result = pins()
    # Include workers, drawings and transport too, beyond the original engine
    # fixture's deliberately narrower source inventory. Hash raw UTF-8 bytes;
    # do not normalize line endings or omit inconvenient source differences.
    result['input_and_source_sha256'].update({
        str(p.relative_to(BACKEND)): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted((BACKEND/'app').rglob('*.py'))})
    for name in ('desktop_main.py','panel-backend.spec','requirements-desktop.txt',
                 'app/geometry/freecad-1.0.2-linux-x86_64.json.gz'):
        result['input_and_source_sha256'][name] = hashlib.sha256((BACKEND/name).read_bytes()).hexdigest()
    return result


def verify_source_revision(observed=None):
    revision = json.loads(CURRENT.read_text())
    assert revision['schema_version'] == 'source-revision-1'
    assert revision['part2b_source'] == dict(path='source-revisions/p5-t11-part2b-native.json', sha256=PART2B_SHA256)
    assert hashlib.sha256(PART2B.read_bytes()).hexdigest() == PART2B_SHA256
    part2b = json.loads(PART2B.read_text())
    assert part2b['parent'] == dict(path='db-pipeline-5/pins.json', sha256=PARENT_SHA256)
    assert hashlib.sha256(PARENT.read_bytes()).hexdigest() == PARENT_SHA256
    assert part2b['previous_source'] == dict(path='source-revisions/p5-t11-02.json', sha256=PREVIOUS_SHA256)
    assert hashlib.sha256(PREVIOUS.read_bytes()).hexdigest() == PREVIOUS_SHA256
    assert part2b['part2a_source'] == dict(path='source-revisions/p5-t11-part2a.json', sha256=PART2A_SHA256)
    assert hashlib.sha256(PART2A.read_bytes()).hexdigest() == PART2A_SHA256
    current = part2b['pins']
    current['input_and_source_sha256'].update(revision['changed_source_sha256'])
    assert current == (current_source_pins() if observed is None else observed)
    return revision
