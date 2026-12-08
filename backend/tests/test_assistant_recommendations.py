import pytest

from app.ai.context import ContextApproval, build_context
from app.ai.contracts import ProviderUnavailableError
from app.ai.recommendations import placement_alternative, recommend_candidates
from app.ai.retrieval import KnowledgeExcerpt
from app.models.document import snapshot_sha256
from app.models.requirements import RequirementItem
from app.persistence.assets import content_hash
from app.persistence.repositories import PersistenceError
from app.services.operations.engineering import EngineeringChoices
from app.services.operations.registry import preview_operations
from tests.test_constrained_selection import device, mixed_schedule, selection_inputs
from tests.test_document_contract import document_fixture
from tests.test_physical_operations import rehash
from tests.test_rotated_routing import routing_panel


def test_recommendations_are_pinned_available_and_feasible():
    base = document_fixture()
    base.snapshots.requirements.items.extend((
        RequirementItem(id='load_schedule', label='Synthetic', value=mixed_schedule()),
        RequirementItem(id='phases', label='Phases', value=3),
    ))
    inputs = selection_inputs()
    unavailable = device('unavailable', 16)
    unavailable['specification']['db_engineering']['available'] = False
    catalog = [*inputs['catalog'], unavailable, device('unpinned', 12)]
    manifest = {'component_versions': {row['id']: row['component_version_id']
                                       for row in catalog if row['id'] != 'unpinned'}}
    base.document.pins.catalog_manifest_sha256 = content_hash(manifest)
    base = rehash(base)
    doc = base.document
    entries = tuple(KnowledgeExcerpt(row['id'], row['component_version_id'], 'catalog',
                                     'Synthetic catalog breaker entry.') for row in catalog)
    approval = ContextApproval(doc.project_id, doc.document_id, doc.document_sequence,
        doc.models.requirements.sha256, frozenset(), frozenset(entry.identity for entry in entries))
    context = build_context(base, approval, 'catalog breaker', entries, manifest=manifest)
    result = recommend_candidates(base, context, manifest, catalog, feeder_id='lighting',
                                  scenario_id=inputs['scenario_id'], constraints=inputs['constraints'])
    assert [candidate.candidate_id for candidate in result.candidates] == ['version-small']
    assert context.resolve(result.candidates[0].rationale.citations[0]).version == 'version-small'
    with pytest.raises(ProviderUnavailableError):
        recommend_candidates(base, context, manifest, catalog[1:], feeder_id='lighting',
                             scenario_id=inputs['scenario_id'], constraints=inputs['constraints'])


def test_layout_preview_keeps_exact_locks_and_pins_to_base_sequence():
    base = document_fixture()
    physical, electrical = routing_panel()
    component, part = electrical.components[0], physical.components[0]
    component.id, part.cem_component_id, part.id, part.zone_name = 'QF001', 'QF001', 'PDM-QF001', 'DIN'
    part.placement_locked = True
    base.snapshots.pdm.components = [part]
    base.snapshots.pdm.rails = []
    base.snapshots.cem.components = [component]
    enclosure_version = 'synthetic-enclosure-version'
    manifest = {'component_versions': {component.id: component.component_version_id},
                'enclosure_component_version_id': enclosure_version}
    base.document.pins.catalog_manifest_sha256 = content_hash(manifest)
    base = rehash(base)
    enclosure = dict(code='ENC-1', category='ENCLOSURE', width=600, height=800, depth=250,
        specification=dict(import_source='reviewed-catalog-v1', mounting_plate_offset_x=25,
            mounting_plate_offset_y=30, mounting_plate_offset_z=20,
            mounting_plate_width=550, mounting_plate_height=740))
    choices = EngineeringChoices(components={
        enclosure_version: enclosure, component.component_version_id: dict(width=20, height=40, depth=40,
            engineering_contract=component.engineering_contract.model_dump(mode='json')),
    })
    before = base.model_dump_json()
    result = placement_alternative(base, manifest, choices, 'optimize_existing_placement', 'assistant')
    assert result.moved_components == 0 and result.locked_components == 1
    assert result.proposal.batch.base_sequence == base.document.document_sequence
    assert result.proposal.batch.operations[0].parameters.candidate_sha256 == snapshot_sha256(base.snapshots.pdm)
    assert base.model_dump_json() == before
    with pytest.raises(ProviderUnavailableError):
        placement_alternative(base, manifest, choices, 'ignore locks', 'assistant')
    base.document.document_sequence += 1
    with pytest.raises(PersistenceError, match='Preview base changed'):
        preview_operations(base, result.proposal.batch, choices)
