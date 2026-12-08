"""Conservative numeric DB requirement extraction for human preview."""
from dataclasses import dataclass
from hashlib import sha256
import math
import re
from typing import Literal
from uuid import uuid4

from app.ai.contracts import OperationProposal, ProviderUnavailableError, RequirementQuestion
from app.models.document import ResolvedDocument
from app.models.operations import OperationOrigin, SnapshotPrecondition, UpdateRequirement
from app.services.design_errors import DesignError
from app.services.operations.engineering import EngineeringChoices, update_requirement

SUPPORTED = {
    'supply_voltage': ('supply voltage', 'nominal voltage', 'V'),
    'incomer_rating': ('incomer rating', 'incomer current', 'A'),
    'frequency': ('supply frequency', 'frequency', 'Hz'),
    'num_feeders': ('number of feeders', 'feeder count', 'count'),
}
NUMBER = re.compile(r'[-+]?\d+(?:\.\d+)?')


@dataclass(frozen=True)
class RequirementExtraction:
    proposal: OperationProposal | None
    question: RequirementQuestion | None
    input_sha256: str
    spans: tuple[tuple[int, int], ...]
    uncertainty: Literal['UNCONFIRMED_INPUT', 'NEEDS_CLARIFICATION']


def proposal_for(base, operation, rationale):
    doc = base.document
    return OperationProposal(
        intent='operation_proposal', request_id=uuid4(), proposal_id=operation.origin.proposal_id,
        rationale=rationale,
        batch=dict(batch_id=uuid4(), document_id=doc.document_id,
                   base_sequence=doc.document_sequence, expected_version=doc.lock_version,
                   base_revision_id=doc.base_revision_id, operations=[operation]),
    )


def extract_requirement(text: str, requirement_id: str, base: ResolvedDocument,
                        choices: EngineeringChoices, actor_id: str) -> RequirementExtraction:
    if not text or len(text) > 4000 or requirement_id not in SUPPORTED:
        raise ProviderUnavailableError('CONTEXT_UNAVAILABLE')
    first, second, unit = SUPPORTED[requirement_id]
    question = next((item for item in choices.questions if item.id == requirement_id), None)
    if question is None or (question.unit or ('count' if requirement_id == 'num_feeders' else '')) != unit:
        raise ProviderUnavailableError('CONTEXT_UNAVAILABLE')
    digest = sha256(text.encode()).hexdigest()
    # Match complete clauses and preserve literal input offsets. Extra prose within
    # a clause prevents a proposal rather than letting the parser guess intent.
    statements = list(re.finditer(
        rf'(?:\A|(?<=[;\n.!?]))\s*(?:the\s+)?(?:{first}|{second})\s*(?:is\s+|[:=]\s*)'
        r'(?P<value>[^;\n!?]+?)(?=\.(?:\s|$)|[;\n!?]|$)', text, re.IGNORECASE,
    ))
    spans = tuple(match.span('value') for match in statements)
    reason = 'missing'
    if statements:
        values = [match.group('value').strip() for match in statements]
        numbers = [NUMBER.findall(value) for value in values]
        suffix = r'(?:\s*(?:feeders?|count))?' if unit == 'count' else rf'\s*{re.escape(unit)}'
        parsed = [re.fullmatch(rf'({NUMBER.pattern}){suffix}', value, re.IGNORECASE) for value in values]
        if any(len(group) > 1 for group in numbers) or len({float(n) for group in numbers for n in group}) > 1:
            reason = 'conflicting'
        elif not all(parsed):
            reason = 'ambiguous_unit' if any(numbers) else 'unsupported'
        elif not math.isfinite(float(parsed[0][1])):
            reason = 'unsupported'
        else:
            value = float(parsed[0][1])
            proposal_id = 'assistant-' + uuid4().hex
            operation = UpdateRequirement(
                type='UpdateRequirement', operation_id=uuid4(), proposal_status='PROPOSED',
                origin=OperationOrigin(kind='AI_PROPOSAL', actor_id=actor_id, proposal_id=proposal_id),
                preconditions=SnapshotPrecondition(snapshot_sha256=base.document.models.requirements.sha256),
                target={'requirement_id': requirement_id}, parameters={'value': value},
            )
            try:
                update_requirement(base.model_copy(deep=True), operation, choices)
            except DesignError:
                reason = 'unsupported'
            else:
                proposal = proposal_for(base, operation, dict(kind='suggestion',
                    text='The supplied text states this value. Review the cited input before changing the draft.',
                    object_ids=[requirement_id], citations=[]))
                return RequirementExtraction(proposal, None, digest, spans, 'UNCONFIRMED_INPUT')
    question_text = {
        'missing': f'What is the {first} in {unit}?',
        'ambiguous_unit': f'Can you state the {first} using {unit}?',
        'conflicting': f'Which of the supplied values is the {first} in {unit}?',
        'unsupported': f'What supported value should the {first} use in {unit}?',
    }[reason]
    return RequirementExtraction(None, RequirementQuestion(requirement_id=requirement_id, reason=reason,
                                 expected_unit=unit, question=question_text), digest, spans,
                                 'NEEDS_CLARIFICATION')
