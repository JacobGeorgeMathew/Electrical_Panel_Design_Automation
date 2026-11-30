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
CURRENT = FIXTURES / 'source-revisions/p5-t11-02.json'


def current_source_pins():
    result = pins()
    # Include workers, drawings and transport too, beyond the original engine
    # fixture's deliberately narrower source inventory. Hash raw UTF-8 bytes;
    # do not normalize line endings or omit inconvenient source differences.
    result['input_and_source_sha256'].update({
        str(p.relative_to(BACKEND)): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted((BACKEND/'app').rglob('*.py'))})
    for name in ('desktop_main.py','panel-backend.spec','requirements-desktop.txt'):
        result['input_and_source_sha256'][name] = hashlib.sha256((BACKEND/name).read_bytes()).hexdigest()
    return result


def verify_source_revision(observed=None):
    revision = json.loads(CURRENT.read_text())
    assert revision['schema_version'] == 'source-revision-1'
    assert revision['parent'] == dict(path='db-pipeline-5/pins.json', sha256=PARENT_SHA256)
    assert hashlib.sha256(PARENT.read_bytes()).hexdigest() == PARENT_SHA256
    assert revision['pins'] == (current_source_pins() if observed is None else observed)
    return revision
