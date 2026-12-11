"""Advisory recommendations over pinned catalog and placement inputs."""
from dataclasses import dataclass
from uuid import uuid4

from app.ai.context import DocumentContext, component_versions
from app.ai.contracts import Candidate, CandidateRecommendation, OperationProposal, ProviderUnavailableError, Statement
from app.ai.requirements import proposal_for
from app.engineering.selection import CatalogLock, FeederConstraint, select_feeders
from app.models.document import ResolvedDocument, snapshot_sha256
from app.models.loads import LoadSchedule
from app.models.operations import OperationOrigin, OptimizePlacement, SnapshotPrecondition
from app.services.operations.engineering import EngineeringChoices
from app.services.operations.registry import preview_operations


def recommend_candidates(base: ResolvedDocument, context: DocumentContext, manifest: dict,
                         catalog: list[dict], *, feeder_id: str, scenario_id: str,
                         constraints: tuple[FeederConstraint, ...], locks: tuple[CatalogLock, ...] = (),
                         ) -> CandidateRecommendation:
    context.require_document(base)
    pins = component_versions(base, manifest)
    values = {item.id: item.value for item in base.snapshots.requirements.items}
    if 'load_schedule' not in values or type(values.get('phases')) is not int:
        raise ProviderUnavailableError('CONTEXT_UNAVAILABLE')
    schedule = LoadSchedule.model_validate(values['load_schedule'])
    approved = {item.original.version: item for item in context.excerpts if item.original.kind == 'catalog'}
    rows = [row for row in catalog if row.get('component_version_id') in pins & approved.keys()]
    if not rows or len(rows) > 50:
        raise ProviderUnavailableError('CONTEXT_UNAVAILABLE')
    report = select_feeders(schedule, phases=values['phases'], scenario_id=scenario_id,
                            constraints=constraints, locks=locks, catalog=rows)
    feeder = next((item for item in report.feeders if item.feeder_id == feeder_id), None)
    if feeder is None or feeder.status != 'FEASIBLE_SCREEN':
        raise ProviderUnavailableError('CONTEXT_UNAVAILABLE')
    choices = [item for item in feeder.alternatives if item.status == 'ADMISSIBLE' and
               (not feeder.locked or (item.catalog_id, item.component_version_id) ==
                (feeder.selected_catalog_id, feeder.component_version_id))]
    if not choices:
        raise ProviderUnavailableError('CONTEXT_UNAVAILABLE')
    return CandidateRecommendation(intent='candidate_recommendation', request_id=uuid4(), candidates=[
        Candidate(candidate_id=item.component_version_id, rationale=Statement(
            kind='suggestion', text='This pinned candidate passed the deterministic feeder screens.',
            citations=[approved[item.component_version_id].citation()], object_ids=[]))
        for item in choices[:10]
    ])


@dataclass(frozen=True)
class PlacementComparison:
    proposal: OperationProposal
    moved_components: int
    locked_components: int
    baseline_distance_mm: float
    alternative_distance_mm: float
    baseline_weighted_height: float
    alternative_weighted_height: float
    tradeoff: str


def _placement_metrics(cem, pdm):
    positions = {component.cem_component_id: component.position for component in pdm.components}
    distance = 0.0
    for connection in cem.connections:
        start, end = positions.get(connection.from_component), positions.get(connection.to_component)
        if start is not None and end is not None:
            distance += abs(start.x-end.x) + abs(start.y-end.y) + abs(start.z-end.z)
    heat = sum(component.heat_loss_watts * component.position.y for component in pdm.components)
    return distance, heat


def placement_alternative(base: ResolvedDocument, manifest: dict, choices: EngineeringChoices,
                          goal: str, actor_id: str) -> PlacementComparison:
    """Preview only the existing fixed-budget solver and its supported objective."""
    pins = component_versions(base, manifest)
    doc, pdm, cem = base.document, base.snapshots.pdm, base.snapshots.cem
    if goal != 'optimize_existing_placement' or pdm is None or cem is None or doc.models.pdm is None:
        raise ProviderUnavailableError('CONTEXT_UNAVAILABLE')
    enclosure_version = manifest.get('enclosure_component_version_id')
    if not enclosure_version or enclosure_version not in choices.components:
        raise ProviderUnavailableError('CONTEXT_UNAVAILABLE')
    if any(component.component_version_id not in pins for component in cem.components):
        raise ProviderUnavailableError('CONTEXT_UNAVAILABLE')
    operation = OptimizePlacement(type='OptimizePlacement', operation_id=uuid4(),
        proposal_status='PROPOSED', origin=OperationOrigin(kind='AI_PROPOSAL', actor_id=actor_id,
            proposal_id='assistant-' + uuid4().hex),
        preconditions=SnapshotPrecondition(snapshot_sha256=doc.models.pdm.sha256),
        target={'id': pdm.id}, parameters={'enclosure_component_version_id': enclosure_version})
    rationale = dict(kind='suggestion', text='Compare this placement using the existing prototype solver.',
                     citations=[], object_ids=[pdm.id])
    offered = proposal_for(base, operation, rationale)
    preview = preview_operations(base, offered.batch, choices)
    alternative = preview.candidate.snapshots.pdm
    before = {component.id: component for component in pdm.components}
    after = {component.id: component for component in alternative.components}
    locks = set(doc.generation_intent.locked_placements if doc.generation_intent else ())
    locked = [item for item in before.values() if item.placement_locked or item.cem_component_id in locks]
    if before.keys() != after.keys() or any(after[item.id] != item for item in locked):
        raise ProviderUnavailableError('INVALID_OUTPUT')
    offered.batch.operations[0].parameters.candidate_sha256 = snapshot_sha256(alternative)
    distance_before, heat_before = _placement_metrics(cem, pdm)
    distance_after, heat_after = _placement_metrics(cem, alternative)
    return PlacementComparison(offered, sum(before[id].position != after[id].position for id in before),
        len(locked), distance_before, distance_after, heat_before, heat_after,
        'The objective balances proximity and heat-weighted height. Verify duct routes and physical checks before use.')
