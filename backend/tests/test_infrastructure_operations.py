from copy import deepcopy

import pytest

from app.models.operations import OperationPreviewRequest
from app.services.design_errors import DesignError
from app.services.operations.registry import preview_operations
from app.persistence.operations import OperationBatchRepository
from app.services.document_service import DocumentService
from tests.test_document_contract import document_fixture
from tests.test_physical_operations import physical_request
from tests.test_operation_persistence import persisted_base,load
from tests.test_operation_history import history_request,assert_semantics


def command(base,kind,target,parameters):
    body=physical_request(base).model_dump(mode='json')
    body['operations'][0].update(type=kind,target=target,parameters=parameters)
    return OperationPreviewRequest.model_validate(body)


def rail_edit(base,relocate=False):
    c=base.snapshots.pdm.components[0]
    return command(base,'ModifyDINRail',dict(id='rail-1'),dict(position_mm=dict(x=55,y=200,z=30),length_mm=495,
        relocations=[dict(target=dict(cem_component_id=c.cem_component_id,pdm_component_id=c.id),
                          position_mm=dict(x=c.position.x+5,y=c.position.y,z=c.position.z))] if relocate else []))


def lock(base,locked=True):
    c=base.snapshots.pdm.components[0]
    return command(base,'SetPlacementLock',dict(cem_component_id=c.cem_component_id,pdm_component_id=c.id),dict(locked=locked))


def test_rail_dependencies_are_explicit_atomic_and_invalidate_routes():
    base=document_fixture();before=deepcopy(base)
    with pytest.raises(DesignError,match='explicit dependent'):
        preview_operations(base,rail_edit(base))
    assert base==before
    result=preview_operations(base,rail_edit(base,True))
    pdm=result.candidate.snapshots.pdm
    assert pdm.rails[0].x==55 and pdm.components[0].position.x==130.5
    assert pdm.components[0].rail_id=='rail-1'
    assert pdm.routes==base.snapshots.pdm.routes
    assert {'routes','physical_validation','bom','cad'} <= set(result.dirty_stages)
    assert pdm.validation_results[0].type=='ROUTING'


def test_hard_lock_blocks_movement_rotation_and_dependent_relocation_until_unlocked():
    base=document_fixture();locked=preview_operations(base,lock(base)).candidate
    assert locked.snapshots.pdm.components[0].placement_locked
    assert locked.document.generation_intent.locked_placements==['QF001']
    for request in [physical_request(locked),physical_request(locked,rotation=90),rail_edit(locked,True)]:
        with pytest.raises(DesignError,match='Unlock'):preview_operations(locked,request)
    unlocked=preview_operations(locked,lock(locked,False)).candidate
    assert unlocked.document.generation_intent.locked_placements==[]
    preview_operations(unlocked,rail_edit(unlocked,True))


@pytest.mark.parametrize('kind',['rail','duct','lock'])
def test_durable_undo_restores_infrastructure_locks_and_references(postgres_database,kind):
    key,base=persisted_base(postgres_database)
    request=(rail_edit(base,True) if kind=='rail' else lock(base) if kind=='lock' else
        command(base,'ModifyCableDuct',dict(id='duct-1'),dict(position_mm=dict(x=50,y=300,z=20),length_mm=450)))
    repo=OperationBatchRepository(postgres_database)
    repo.commit(key,request,'edit-'+kind)
    forward=load(postgres_database,key)
    repo.apply_history(key,history_request(forward,request.batch_id),'undo-'+kind)
    assert_semantics(load(postgres_database,key),base)


def test_changed_duct_save_is_a_fenced_invalid_draft_not_a_revision(postgres_database):
    from types import SimpleNamespace
    from app.models.document_api import DocumentSave
    from app.services.publish_service import publish,PublishRequest
    from app.persistence.repositories import PersistenceError
    from tests.test_design_document_storage import row_images
    key,base=persisted_base(postgres_database)
    untouched=row_images(postgres_database.engine,{'project_revisions','generated_artifacts'})
    edit=command(base,'ModifyCableDuct',dict(id='duct-1'),dict(position_mm=dict(x=50,y=400,z=20),length_mm=450))
    OperationBatchRepository(postgres_database).commit(key,edit,'duct-draft')
    changed=load(postgres_database,key)
    assert changed.snapshots.pdm.validation_results[0].type=='ROUTING'
    saved=DocumentService(postgres_database).save(key,DocumentSave(document_id=changed.document.document_id,
        expected_version=changed.document.lock_version,expected_document_sequence=changed.document.document_sequence,
        requirements=changed.snapshots.requirements,configuration=changed.document.configuration))
    assert saved.snapshots.pdm==changed.snapshots.pdm
    with pytest.raises(PersistenceError) as failure:
        publish(SimpleNamespace(db=postgres_database),key,PublishRequest(document_id=saved.document.document_id,
            expected_document_sequence=saved.document.document_sequence,expected_version=saved.document.lock_version,report_signature='0'*64))
    assert failure.value.code=='PUBLISH_STAGE_STALE'
    assert row_images(postgres_database.engine,untouched.keys())==untouched
