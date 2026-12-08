import pytest

from app.ai.context import ContextApproval, build_context
from app.ai.contracts import ProviderUnavailableError
from app.ai.explanation import (calculation_excerpt, check_excerpt, explain_calculation,
                                explain_selection, review_design, selection_excerpt)
from app.models.cem import CalculationResult
from app.services.validation_report import build_validation_report
from tests.test_document_contract import document_fixture
from tests.test_physical_operations import rehash


def test_stored_facts_and_review_keep_exact_check_statuses_and_unresolved():
    base = document_fixture()
    base.snapshots.cem.calculations.append(CalculationResult(id='calc', label='Synthetic',
        type='TEST', value=230, unit='V', formula_used='V = I * R'))
    base = rehash(base)
    doc = base.document
    report = build_validation_report(base.snapshots.cem, base.snapshots.pdm, revision_id=doc.base_revision_id)
    unresolved = next(check for check in report.checks if check.status == 'UNRESOLVED')
    entries = (calculation_excerpt(base, 'calc'), check_excerpt(base, unresolved))
    approval = ContextApproval(doc.project_id, doc.document_id, doc.document_sequence,
        doc.models.requirements.sha256, frozenset(), frozenset(entry.identity for entry in entries),
        frozenset({unresolved.rule.rule_version}))
    context = build_context(base, approval, 'stored prototype calculation validation', entries)
    explanation = explain_calculation(base, context, 'calc')
    assert [item.kind for item in explanation.statements] == ['stored_fact', 'assumption', 'suggestion']
    assert '230.0 V' in explanation.statements[0].text
    assert 'V = I * R' in explanation.statements[0].text
    assert context.resolve(explanation.statements[0].citations[0]) == entries[0]
    review = review_design(base, context, report, (unresolved.rule.id,))
    assert review.response.findings[0].observed_status == 'UNRESOLVED'
    assert review.response.findings[0].explanation.kind == 'unavailable'
    assert set(review.unresolved_check_ids) == {check.rule.id for check in report.checks
                                              if check.status == 'UNRESOLVED' or not check.current}
    with pytest.raises(ProviderUnavailableError):
        review_design(base, context, report, ('invented-rule',))
    with pytest.raises(ProviderUnavailableError):
        explain_calculation(base, context, 'invented-object')


def test_selection_explanation_cites_exact_stored_choice_and_refuses_alien_version():
    from app.engineering.selection import FeederSelection

    base = document_fixture()
    part = base.snapshots.cem.components[0]
    part.component_version_id = 'synthetic-v1'
    base = rehash(base)
    doc = base.document
    selection = FeederSelection(feeder_id='feeder', component_id=part.id, phase_assignment='L1',
        design_current_a=10, selected_catalog_id=part.catalog_id, component_version_id=part.component_version_id,
        alternatives=(), rejected=(), status='FEASIBLE_SCREEN', locked=True, rationale='Synthetic')
    entry = selection_excerpt(base, selection)
    approval = ContextApproval(doc.project_id, doc.document_id, doc.document_sequence,
                               doc.models.requirements.sha256, frozenset(), frozenset({entry.identity}))
    context = build_context(base, approval, 'deterministic catalog', (entry,))
    result = explain_selection(base, context, selection).statements[0]
    assert result.kind == 'stored_fact' and 'manual catalog version' in result.text
    assert context.resolve(result.citations[0]) == entry
    with pytest.raises(ProviderUnavailableError):
        explain_selection(base, context, selection.model_copy(update={'component_version_id': 'alien'}))
