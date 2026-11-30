"""Current source integrity is distinct from frozen historical CAD expectations."""
from copy import deepcopy
import hashlib

import pytest

from tests.source_provenance import BACKEND, PARENT, PARENT_SHA256, current_source_pins, verify_source_revision


def test_current_revision_covers_worker_document_and_engine_sources():
    observed = current_source_pins()
    revision = verify_source_revision(observed)
    assert revision['base_git_commit'] == '5abca57b86cc783664c7a646226a545fdd112d83'
    assert {str(p.relative_to(BACKEND)) for p in (BACKEND/'app').rglob('*.py')} <= set(observed['input_and_source_sha256'])
    assert hashlib.sha256(PARENT.read_bytes()).hexdigest() == PARENT_SHA256


@pytest.mark.parametrize('path', ['app/services/project_service.py', 'app/jobs/worker.py',
                                  'app/services/wire_geometry.py', 'app/documents/drawings.py'])
def test_source_drift_cannot_be_hidden_by_unchanged_engine_label(path):
    observed = deepcopy(current_source_pins())
    observed['input_and_source_sha256'][path] = '0'*64
    with pytest.raises(AssertionError):
        verify_source_revision(observed)


def test_historical_parent_corruption_is_rejected(monkeypatch):
    read_bytes = type(PARENT).read_bytes
    monkeypatch.setattr(type(PARENT), 'read_bytes', lambda path: b'changed historical manifest'
                        if path == PARENT else read_bytes(path))
    with pytest.raises(AssertionError):
        verify_source_revision()
