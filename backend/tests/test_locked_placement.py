from copy import deepcopy

import pytest

from app.algorithms.cp_sat_placement import CPSATPlacementOptimizer
from app.models.pdm import PhysicalZone, Position3D, AccessEnvelope
from tests.test_rotated_routing import routing_panel


def board():
    p,c=routing_panel()
    p.zones=[PhysicalZone(name='GENERAL',x_min=100,x_max=350,y_min=80,y_max=240,z_min=20,z_max=100)]
    b=p.components[0].model_copy(deep=True);b.id='PDM-B';b.cem_component_id='B';b.position.x=250
    e=c.components[0].model_copy(deep=True);e.id='B'
    p.components.append(b);c.components.append(e)
    c.connections[0].to_component='B';c.connections[0].to_terminal='OUT'
    return p,c


def test_locked_pose_identity_and_fixed_infrastructure_survive_optimization():
    p,c=board();p.components[0].position.x=150.1250000001;p.components[0].placement_locked=True
    before=deepcopy(p)
    result=CPSATPlacementOptimizer().solve_existing(p,c)
    assert result.feasible,result.message
    a=next(q for q in result.components if q.cem_component_id=='A')
    assert a==before.components[0]
    assert {q.id for q in result.components}=={q.id for q in p.components}
    assert p==before and result.rails==p.rails
    assert 'hard constraints' in result.message


@pytest.mark.parametrize('fault',['outside-zone','overlap','unknown-lock','invalid-mounting','duplicate-placement','duplicate-electrical'])
def test_impossible_locks_are_infeasible_never_relaxed_for_objectives(fault):
    p,c=board();locks=['A','B']
    if fault=='outside-zone':p.components[0].position.x=90
    elif fault=='overlap':p.components[1].position=p.components[0].position.model_copy()
    elif fault=='unknown-lock':locks.append('MISSING')
    elif fault=='invalid-mounting':p.components[0].position.z=21
    elif fault=='duplicate-placement':p.components.append(p.components[0].model_copy(deep=True))
    else:c.components.append(c.components[0].model_copy(deep=True))
    result=CPSATPlacementOptimizer().solve_existing(p,c,locks)
    assert not result.feasible and result.status=='INFEASIBLE'
    assert result.components==[]


def test_missing_permissions_are_unresolved_and_service_access_is_hard():
    p,c=board();c.components[0].engineering_contract=None
    assert CPSATPlacementOptimizer().solve_existing(p,c).status=='UNRESOLVED'
    p,c=board()
    envelope=AccessEnvelope(local_min=Position3D(x=20,y=0,z=0),local_max=Position3D(x=130,y=40,z=40))
    p.components[0].access_envelopes=[envelope]
    c.components[0].engineering_contract.mounting.permitted_mountings.value[0].geometry.value.access_envelopes=[envelope]
    result=CPSATPlacementOptimizer().solve_existing(p,c,['A','B'])
    assert not result.feasible and result.status=='INFEASIBLE'


def test_explicit_operation_proposal_explains_objective_and_fences_acceptance():
    from app.services.operations.engineering import EngineeringChoices
    from app.services.operations.registry import preview_operations
    from app.persistence.operations import _prepare
    from app.persistence.repositories import PersistenceError
    from app.models.document import snapshot_sha256
    from tests.test_document_contract import document_fixture
    from tests.test_physical_operations import rehash
    from tests.test_infrastructure_operations import command
    base=document_fixture();p,c=routing_panel();e,part=c.components[0],p.components[0]
    e.id='QF001';part.cem_component_id='QF001';part.id='PDM-QF001';part.zone_name='DIN'
    base.snapshots.pdm.components=[part];base.snapshots.cem.components=[e];base.snapshots.pdm.rails=[]
    base=rehash(base)
    row=dict(code='ENC-1',category='ENCLOSURE',width=600,height=800,depth=250,
        specification=dict(import_source='reviewed-catalog-v1',mounting_plate_offset_x=25,mounting_plate_offset_y=30,
            mounting_plate_offset_z=20,mounting_plate_width=550,mounting_plate_height=740))
    choices=EngineeringChoices(components={'synthetic-enclosure-version':row,e.component_version_id:dict(
        width=20,height=40,depth=40,engineering_contract=e.engineering_contract.model_dump(mode='json'))})
    request=command(base,'OptimizePlacement',dict(id=base.snapshots.pdm.id),dict(enclosure_component_version_id='synthetic-enclosure-version'))
    preview=preview_operations(base,request,choices)
    assert 'hard constraints' in preview.objective_explanations[str(request.operations[0].operation_id)]
    with pytest.raises(PersistenceError,match='exact optimization preview'):_prepare(base,request,choices)
    request.operations[0].parameters.candidate_sha256=snapshot_sha256(preview.candidate.snapshots.pdm)
    assert _prepare(base,request,choices).after.snapshots.pdm==preview.candidate.snapshots.pdm
    # A soft score or manual move cannot bypass an already known functional zone.
    from app.services.design_errors import DesignError
    from tests.test_physical_operations import physical_request
    base.snapshots.pdm.zones[0].x_min=100;base=rehash(base)
    with pytest.raises(DesignError) as error:
        preview_operations(base,physical_request(base,dict(x=90,y=120,z=20)))
    assert 'ZONE' in {v['type'] for v in error.value.details['violations']}
