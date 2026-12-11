from hashlib import sha256

import pytest

from app.ai.requirements import extract_requirement
from app.models.requirements import QuestionSchema
from app.persistence.operations import _prepare
from app.persistence.repositories import PersistenceError
from app.services.operations.engineering import EngineeringChoices
from app.services.operations.registry import preview_operations
from tests.test_document_contract import document_fixture


def settings():
    from tests.test_physical_operations import rehash

    base = document_fixture()
    item = base.snapshots.requirements.items[0]
    item.id = 'supply_voltage'
    item.unit = 'V'
    item.value = 400
    base = rehash(base)
    choices = EngineeringChoices(questions=(QuestionSchema(id=item.id, label='Supply voltage',
        type='number', unit='V', validation={'min': 100, 'max': 500}),))
    return base, choices


@pytest.mark.parametrize(('text', 'reason'), [
    ('No input.', 'missing'), ('Supply voltage is 230.', 'ambiguous_unit'),
    ('Supply voltage is 230 or 400 V.', 'conflicting'),
    ('Supply voltage is 230 V; supply voltage is 400 V.', 'conflicting'),
    ('Supply voltage is 2300 V.', 'unsupported'),
])
def test_ambiguous_or_unsupported_values_only_ask(text, reason):
    base, choices = settings()
    before = base.model_dump_json()
    result = extract_requirement(text, 'supply_voltage', base, choices, 'assistant')
    assert result.question.reason == reason and result.proposal is None
    assert base.model_dump_json() == before


def test_literal_source_span_and_shared_preview_preserve_provenance():
    base, choices = settings()
    text = 'The supply voltage is 230 V.'
    before = base.model_dump_json()
    result = extract_requirement(text, 'supply_voltage', base, choices, 'assistant')
    assert result.input_sha256 == sha256(text.encode()).hexdigest()
    assert [text[start:end] for start, end in result.spans] == ['230 V']
    assert result.uncertainty == 'UNCONFIRMED_INPUT'
    preview = preview_operations(base, result.proposal.batch, choices)
    item = preview.candidate.snapshots.requirements.items[0]
    assert (item.value, item.state, item.source) == (230, 'PROPOSED', 'AI_PROPOSAL')
    assert base.model_dump_json() == before
    with pytest.raises(PersistenceError) as error:
        _prepare(base, result.proposal.batch, choices)
    assert error.value.code == 'OPERATION_PROPOSAL_REQUIRES_ACCEPTANCE'
