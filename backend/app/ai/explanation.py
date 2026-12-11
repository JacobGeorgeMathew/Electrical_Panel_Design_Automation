"""Render advisory explanations from verified, approved stored projections."""
from dataclasses import dataclass
import re
from uuid import uuid4

from app.ai.context import DocumentContext, UNITS
from app.ai.contracts import DesignReview, Explanation, ProviderUnavailableError, ReviewFinding, Statement
from app.ai.retrieval import KnowledgeExcerpt
from app.engineering.selection import FeederSelection
from app.models.document import ResolvedDocument, snapshot_sha256
from app.models.validation import ValidationReport, ValidationResult


def _cite(context: DocumentContext, evidence: KnowledgeExcerpt):
    return [entry.citation() for entry in context.excerpts
            if entry.original.identity == evidence.identity]


def calculation_excerpt(base: ResolvedDocument, calculation_id: str) -> KnowledgeExcerpt:
    doc, cem = base.document, base.snapshots.cem
    if cem is None or doc.models.cem is None or snapshot_sha256(cem) != doc.models.cem.sha256:
        raise ProviderUnavailableError('CONTEXT_UNAVAILABLE')
    row = next((item for item in cem.calculations if item.id == calculation_id), None)
    if row is None:
        raise ProviderUnavailableError('INVALID_OUTPUT')
    available = row.status in {'VALID', 'CALCULATED'} and row.unit in UNITS | {'VA', 'kVA', 'mm²', 'W/L'}
    text = (f'Stored prototype calculation value: {row.value!r} {row.unit}.'
            if available else 'A supported calculation value is unavailable in the stored evidence.')
    formula = row.formula_used
    if available and '=' in formula and re.fullmatch(r'[A-Za-z0-9_%√Δ∑+*/().<>= -]{1,160}', formula):
        terms = set(re.findall(r'[A-Za-z]+', formula.casefold()))
        if not terms & {'approved', 'certified', 'certification', 'compliant', 'compliance', 'verified'}:
            text += f' Recorded formula: {formula}.'
    return KnowledgeExcerpt(f'calculation:{row.id}', doc.models.cem.sha256, 'document', text,
                            (doc.project_id, doc.document_id))


def explain_calculation(base: ResolvedDocument, context: DocumentContext, calculation_id: str) -> Explanation:
    context.require_document(base)
    evidence = calculation_excerpt(base, calculation_id)
    citations = _cite(context, evidence)
    rows = [Statement(kind='unavailable', text='Approved calculation evidence is unavailable.',
                      object_ids=[calculation_id], citations=[])]
    if citations:
        recorded = evidence.text.startswith('Stored')
        rows = [
            Statement(kind='stored_fact' if recorded else 'unavailable', text=evidence.text,
                      object_ids=[calculation_id], citations=citations),
            Statement(kind='assumption', text='The stored calculation uses a prototype method.',
                      object_ids=[calculation_id], citations=citations),
            Statement(kind='suggestion', text='Review the applicable method and inputs before engineering use.',
                      object_ids=[calculation_id], citations=citations),
        ]
    return Explanation(intent='explanation', request_id=uuid4(), statements=rows)


def selection_excerpt(base: ResolvedDocument, selection: FeederSelection) -> KnowledgeExcerpt:
    doc, cem = base.document, base.snapshots.cem
    if cem is None or doc.models.cem is None or snapshot_sha256(cem) != doc.models.cem.sha256:
        raise ProviderUnavailableError('CONTEXT_UNAVAILABLE')
    component = next((item for item in cem.components if item.id == selection.component_id), None)
    if component is None or (selection.component_version_id, selection.selected_catalog_id) != (
        component.component_version_id, component.catalog_id,
    ):
        raise ProviderUnavailableError('INVALID_OUTPUT')
    if selection.status == 'FEASIBLE_SCREEN':
        rationale = ('The deterministic screen retained the exact manual catalog version after hard checks.'
                     if selection.locked else
                     'The deterministic screen selected an admissible catalog version for the feeder.')
    else:
        rationale = 'A usable catalog selection is unavailable in the stored screen.'
    return KnowledgeExcerpt(f'selection:{component.id}', doc.models.cem.sha256, 'document', rationale,
                            (doc.project_id, doc.document_id))


def explain_selection(base: ResolvedDocument, context: DocumentContext,
                      selection: FeederSelection) -> Explanation:
    context.require_document(base)
    evidence = selection_excerpt(base, selection)
    citations = _cite(context, evidence)
    available = bool(citations) and selection.status == 'FEASIBLE_SCREEN'
    statement = Statement(kind='stored_fact' if available else 'unavailable',
                          text=evidence.text if available else 'Approved feasible selection evidence is unavailable.',
                          citations=citations, object_ids=[selection.component_id])
    return Explanation(intent='explanation', request_id=uuid4(), statements=[statement])


def check_excerpt(base: ResolvedDocument, check: ValidationResult) -> KnowledgeExcerpt:
    doc = base.document
    text = f'Stored validation status: {check.status}.'
    if not check.current:
        text += ' The evidence is stale.'
    return KnowledgeExcerpt(f'check:{check.rule.id}', check.rule.rule_version, 'rule', text,
                            (doc.project_id, doc.document_id))


@dataclass(frozen=True)
class ReviewResult:
    response: DesignReview
    unresolved_check_ids: tuple[str, ...]


def review_design(base: ResolvedDocument, context: DocumentContext, report: ValidationReport,
                  check_ids: tuple[str, ...] = ()) -> ReviewResult:
    context.require_document(base)
    doc = base.document
    if (report.project_id, report.panel_id, report.revision_id) != (
        doc.project_id, doc.panel_id, doc.base_revision_id,
    ):
        raise ProviderUnavailableError('CONTEXT_UNAVAILABLE')
    available = {check.rule.id: check for check in report.checks}
    if len(check_ids) > 20 or len(set(check_ids)) != len(check_ids) or not set(check_ids) <= available.keys():
        raise ProviderUnavailableError('INVALID_OUTPUT')
    unresolved = tuple(check.rule.id for check in report.checks
                       if check.status == 'UNRESOLVED' or not check.current)
    selected = check_ids or tuple(dict.fromkeys((*unresolved, *available)))[:20]
    if not selected:
        raise ProviderUnavailableError('CONTEXT_UNAVAILABLE')
    findings = []
    for identifier in selected:
        check = available[identifier]
        evidence = check_excerpt(base, check)
        citations = _cite(context, evidence)
        findings.append(ReviewFinding(check_id=identifier, observed_status=check.status,
            explanation=Statement(
                kind='unavailable' if identifier in unresolved or not citations else 'stored_fact',
                text=(evidence.text if citations else 'No approved excerpt was available for this check.')
                     + (' Review the missing or stale evidence.' if identifier in unresolved else ''),
                object_ids=[check.rule.object_id], citations=citations)))
    return ReviewResult(DesignReview(intent='design_review', request_id=uuid4(), findings=findings), unresolved)
