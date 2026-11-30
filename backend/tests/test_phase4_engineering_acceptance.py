"""Cross-path software acceptance; synthetic evidence grants no engineering approval."""
from copy import deepcopy
from dataclasses import replace
import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from sqlalchemy import select

from app.algorithms.cp_sat_placement import CPSATPlacementOptimizer
from app.models.pdm import AccessEnvelope, Position3D
from app.persistence import models as m
from app.services.design_errors import DesignError
from app.services.operations.physical import validate_placement
from app.services.stages import electrical as e, physical as p
from app.services.stages.cache import StageCache
from app.services.stages.contracts import STAGE_REGISTRY, StageRegistry
from app.services.stages.scheduler import IncrementalScheduler
from app.services.validation_engine import ValidationEngine
from tests.design_baseline_support import CASES, engine
from tests.test_incremental_scheduler import material
from tests.test_locked_placement import board as placement_board


@pytest.fixture(scope='module')
def automatic_board():
    return material(CASES['feasible'][0])


def complete_schedule(count):
    path = Path(__file__).parents[2] / 'frontend/src/types/fixtures/load-schedule-v1.json'
    schedule = json.loads(path.read_text())
    template = schedule['feeders'][0]
    schedule['feeders'] = []
    for index in range(count):
        feeder = deepcopy(template)
        feeder['id'] = f'acceptance-feeder-{index}'
        for load_index, load in enumerate(feeder['loads']):
            load['id'] = f'acceptance-load-{index}-{load_index}'
        schedule['feeders'].append(feeder)
    return schedule


@pytest.mark.parametrize('fault,code', [
    ('complete-unapproved-loads', 'LOAD_METHOD_UNAVAILABLE'),
    ('missing-current', 'INVALID_REQUIREMENTS'),
    ('missing-spd', 'CATALOG_INCOMPLETE'),
    ('undersized-enclosure', 'NO_FEASIBLE_ENCLOSURE'),
])
def test_full_and_incremental_reject_same_inputs_without_changing_history(automatic_board, fault, code):
    base, inputs, _ = deepcopy(automatic_board)
    overrides = {}
    if fault in ('complete-unapproved-loads', 'missing-current'):
        schedule = complete_schedule(CASES['feasible'][0]['num_feeders'])
        if fault == 'missing-current':
            schedule['feeders'][0]['loads'][0]['connected_current'].update(state='MISSING', value=None)
        overrides['load_schedule'] = schedule
        answers = {**inputs.requirements.answers.read(), **overrides}
        inputs = replace(inputs, requirements=inputs.requirements.model_copy(update={
            'answers': e.Snapshot[dict].capture(answers)}))
    oracle = engine(CASES['feasible'][0], 'ENC_800_1000_300' if fault == 'undersized-enclosure' else None)
    if fault == 'missing-spd':
        rows = [row for row in inputs.components.rows.read() if row['category'] != 'SPD']
        inputs = replace(inputs, components=inputs.components.model_copy(update={
            'rows': e.Snapshot[list[dict]].capture(rows)}))
        from app.persistence.repositories import MemoryComponents
        oracle.comp_repo = MemoryComponents(rows)
        oracle.comp_selector.comp_repo = oracle.comp_repo
    elif fault == 'undersized-enclosure':
        base.document.configuration['enclosure_id'] = 'ENC_800_1000_300'
    base.document.dirty_stages = ['requirements']
    before = base.model_dump(mode='json')
    project_before = deepcopy(oracle.project_repo.get_by_id(base.document.project_id))
    with pytest.raises(DesignError) as full_error:
        oracle.generate_design(base.document.project_id, overrides, persist_requirements=False)
    assert full_error.value.code == code
    for force_full in (False, True):
        scheduler = IncrementalScheduler()
        with pytest.raises(DesignError) as stage_error:
            scheduler.run(base, inputs, force_full=force_full)
        assert stage_error.value.code == code
        assert scheduler.records[-1].status == 'FAILED'
        assert all(record.adapter != 'cad' for record in scheduler.records)
        assert base.model_dump(mode='json') == before
    assert oracle.project_repo.get_by_id(base.document.project_id) == project_before


@pytest.mark.parametrize('fault,violation', [
    ('zone', 'ZONE'), ('overlap', 'OVERLAP'), ('mounting', 'MOUNTING'),
    ('access', 'ACCESSIBILITY'), ('thermal', 'THERMAL'),
])
def test_manual_generation_validator_and_optimizer_share_hard_placement_rejection(fault, violation):
    pdm, cem = placement_board()
    # Isolate placement: routing remains a separately required downstream stage.
    cem.connections = []
    cem.nets = []
    if fault == 'zone':
        pdm.components[0].position.x = 90
    elif fault == 'overlap':
        pdm.components[1].position = pdm.components[0].position.model_copy()
    elif fault == 'mounting':
        pdm.components[0].position.z = 21
    elif fault == 'access':
        envelope = AccessEnvelope(local_min=Position3D(x=20, y=0, z=0),
                                  local_max=Position3D(x=130, y=40, z=40))
        pdm.components[0].access_envelopes = [envelope]
        cem.components[0].engineering_contract.mounting.permitted_mountings.value[0].geometry.value.access_envelopes = [envelope]
    else:
        pdm.total_heat_loss_watts = 100
        pdm.components[0].heat_loss_watts = cem.components[0].heat_loss = 100
    before = pdm.model_dump(mode='json'), cem.model_dump(mode='json')
    violations = ValidationEngine().validate_pdm(pdm.model_copy(deep=True), cem)
    assert any(v.type == violation for v in violations)
    with pytest.raises(DesignError) as manual_error:
        validate_placement(pdm, SimpleNamespace(operation_id='acceptance-placement'), cem)
    assert manual_error.value.code == 'OPERATION_PHYSICAL_CONSTRAINT'
    assert violation in {v['type'] for v in manual_error.value.details['violations']}
    context = e.ElectricalContext(project_id=cem.project_id, panel_id=cem.panel_id,
                                  engine_version='fixture-engine-1')
    with pytest.raises(DesignError) as generation_error:
        p.physical_validation_stage(p.PhysicalValidationInput(context=context,
            cem=e.Snapshot[type(cem)].capture(cem), pdm=p.PhysicalSnapshot.capture(pdm)))
    assert generation_error.value.code == 'PHYSICAL_VALIDATION_FAILED'
    assert violation in {v['type'] for v in generation_error.value.details['violations']}
    result = CPSATPlacementOptimizer().solve_existing(pdm, cem, ['A', 'B'])
    assert not result.feasible and result.status == 'INFEASIBLE'
    assert result.components == []
    assert (pdm.model_dump(mode='json'), cem.model_dump(mode='json')) == before


@pytest.mark.parametrize('force_full', [False, True])
def test_unavailable_calculation_algorithm_cannot_execute_old_adapter(automatic_board, monkeypatch, force_full):
    from app.services.stages import cache as cache_module
    base, inputs, _ = deepcopy(automatic_board)
    base.document.dirty_stages = ['calculations']
    before = base.model_dump(mode='json')
    # Simulate deployment contract drift, not an invented approved method.
    registry = StageRegistry(stages=tuple(stage.model_copy(update={
        'algorithm_version': 'db-calculations-unavailable'}) if stage.id == 'calculations'
        else stage for stage in STAGE_REGISTRY.stages))
    monkeypatch.setattr(cache_module, 'STAGE_REGISTRY', registry)
    called = []
    def execute(name, value, signature):
        called.append(name)
        return cache_module.ADAPTERS[name].execute(value)
    with pytest.raises(ValueError, match='algorithm version differs'):
        IncrementalScheduler(execute_adapter=execute).run(base, inputs, force_full=force_full)
    assert called == (['requirements'] if force_full else [])
    assert base.model_dump(mode='json') == before


def test_changed_rule_pin_invalidates_cached_full_and_incremental_without_rewriting_history(api, postgres_database):
    from app.services.document_service import DocumentService
    from app.services.project_service import ProjectService
    from app.services.recompute import materialize
    from tests.test_design_document_storage import row_images
    from tests.test_postgres import create

    db = postgres_database
    api.app.state.cad_executor.shutdown()
    project_id = create(api)['id']
    source = DocumentService(db).load(project_id)
    base, inputs = materialize(ProjectService(db), source)
    cache = StageCache(db)
    preserved = row_images(db.engine, {'projects', 'design_documents', 'design_document_snapshots',
        'project_revisions', 'cem_snapshots', 'pdm_snapshots', 'revision_output_snapshots', 'generated_artifacts'})
    first = IncrementalScheduler(cache=cache).run(base, inputs, force_full=True)
    with db.sessions() as session:
        old_rows = [dict(row) for row in session.execute(select(m.stage_results)).mappings()]
    changed = deepcopy(base)
    # A synthetic version transition with identical rules tests invalidation even
    # when arithmetic stays equal; it does not approve a runtime catalog upgrade.
    newer = inputs.requirements.rules.rules_version + '-p4-t15-test'
    changed.document.pins.catalog_versions['rules'] = newer
    changed.document.dirty_stages = list(STAGE_REGISTRY.invalidate(['pins.catalog_versions.rules']).stages)
    assert changed.document.dirty_stages == list(STAGE_REGISTRY.ordered_ids())
    updated = replace(inputs, requirements=inputs.requirements.model_copy(update={
        'rules': inputs.requirements.rules.model_copy(update={'rules_version': newer})}))
    incremental = IncrementalScheduler(cache=cache).run(changed, updated)
    full = IncrementalScheduler().run(changed, updated, force_full=True)
    assert incremental.candidate == full.candidate
    assert incremental.candidate.snapshots == first.candidate.snapshots
    assert incremental.cad == full.cad == first.cad
    assert incremental.bom == full.bom == first.bom
    # A failed smaller-enclosure route is a real execution record, not a cache
    # miss for the final successful enclosure. Compare every attempted signature
    # rather than collapsing candidate retries into one row per adapter.
    assert any(record.status == 'FAILED' and record.adapter == 'routes' for record in incremental.records)
    assert all(record.status in {'EXECUTED','FAILED'} and record.executions==1 for record in incremental.records)
    assert {r.adapter for r in incremental.records} == {r.adapter for r in first.records}
    previous = {r.input_signature for r in first.records}
    assert all(record.input_signature not in previous for record in incremental.records)
    reused = IncrementalScheduler(cache=cache).run(changed, updated, force_full=True)
    successes = {r.input_signature for r in incremental.records if r.status=='EXECUTED'}
    assert [r.input_signature for r in reused.records]==[r.input_signature for r in incremental.records]
    for record in reused.records:
        if record.input_signature in successes:
            assert record.status=='CACHED' and record.executions==0
        else:
            # Failed attempts cannot become reusable success entries.
            assert record.status=='FAILED' and record.executions==1
    with db.sessions() as session:
        retained = [dict(row) for row in session.execute(select(m.stage_results).where(
            m.stage_results.c.id.in_([row['id'] for row in old_rows]))).mappings()]
    assert {row['id']: row for row in retained} == {row['id']: row for row in old_rows}
    assert row_images(db.engine, preserved.keys()) == preserved
    assert DocumentService(db).load(project_id) == source
