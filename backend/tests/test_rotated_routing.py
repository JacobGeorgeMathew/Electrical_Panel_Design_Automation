"""Synthetic orientation evidence: tests do not approve manufacturer mountings."""
import pytest
import json
from pathlib import Path

from app.geometry.permissions import mounting_geometry, permitted_rotations, validate_rotations
from app.geometry.transforms import terminal_anchor
from app.models.catalog_engineering import EngineeringCatalogContract
from app.models.cem import CanonicalEngineeringModel, ComponentRef, ConnectionRef, NetRef
from app.models.pdm import CableDuct, PhysicalComponent, PhysicalDesignModel,PhysicalZone
from app.services.physical_routing import reroute_placement
from app.services.operations.engineering import EngineeringChoices
from app.services.operations.registry import preview_operations
from app.services.design_errors import DesignError
from tests.test_document_contract import document_fixture
from tests.test_physical_operations import rehash, physical_request


def synthetic_contract():
    return EngineeringCatalogContract.model_validate(json.loads((Path(__file__).parent /
        'fixtures/geometry_transforms/synthetic-orientation.json').read_text()))


def routing_panel(angle=0):
    electrical=ComponentRef(id='A',catalog_id='SYNTHETIC',component_version_id='synthetic-version-1',name='A',
        category='TEST',current_rating=1,breaking_capacity=1,poles=1,mounting='PLATE',
        width=20,height=40,depth=40,heat_loss=0,cad_model='',terminals=[dict(id='OUT',x=10.,y=40.,z=20.)],
        engineering_contract=synthetic_contract())
    geometry=mounting_geometry(electrical)
    part=PhysicalComponent(id='PDM-A',cem_component_id='A',name='A',category='TEST',
        position=dict(x=150,y=120,z=20),width=20,height=40,depth=40,rotation_deg=angle,
        zone_name='GENERAL',heat_loss_watts=0,cad_model='',terminals=electrical.terminals,
        mounting_constraint=geometry.constraint,access_envelopes=geometry.access_envelopes)
    connection=ConnectionRef(id='C1',from_component='A',from_terminal='OUT',
        to_component='PANEL_ROOT',to_terminal='EARTH_STUD',net_id='N1',wire_class='PE',
        insulation_diameter_mm=3)
    cem=CanonicalEngineeringModel(project_id='P',panel_id='P',components=[electrical],connections=[connection],
        nets=[NetRef(id='N1',name='N1',voltage_level=0,wire_class='PE',connections=[connection])])
    pdm=PhysicalDesignModel(id='PDM',project_id='P',panel_id='P',enclosure_id='E',ip_rating='IP54',
        enclosure_width=400,enclosure_height=300,enclosure_depth=150,mounting_plate_z=20,components=[part],
        zones=[PhysicalZone(name='GENERAL',x_min=0,x_max=400,y_min=0,y_max=300,z_min=20,z_max=145)],
        ducts=[CableDuct(id='D1',label='Left',x=20,y=20,z=20,width=40,height=260,depth=60,
                        orientation='VERTICAL',usable_area_mm2=36*58)])
    return pdm,cem


@pytest.mark.parametrize('angle',[-90,0,90,180])
def test_all_enabled_orientations_route_with_exact_terminal_and_connection_ids(angle):
    pdm,cem=routing_panel(angle)
    assert permitted_rotations(cem.components[0],pdm.components[0])==(-90,0,90,180)
    validate_rotations(pdm,cem)
    reroute_placement(pdm,cem)
    assert pdm.validation_results==[]
    assert len(pdm.routes)==1
    route=pdm.routes[0]
    assert route.id=='ROUTE-C1' and route.conductor_id=='C1'
    assert (route.from_terminal,route.to_terminal)==('OUT','EARTH_STUD')
    assert tuple(route.waypoints[0].model_dump().values())==terminal_anchor(pdm.components[0],'OUT')
    assert route.geometry is not None and route.geometry.status=='PASS'
    assert route.dimension_source=='declared-unverified'
    assert any(check['type']=='CONDUCTOR_DIMENSIONS' and check['status']=='UNRESOLVED' for check in route.validation_checks)


@pytest.mark.parametrize('angle',[45,89.99999,270,360,-360])
def test_no_angle_normalization_or_backend_bypass(angle):
    pdm,cem=routing_panel(angle)
    reroute_placement(pdm,cem)
    assert not pdm.routes and pdm.validation_results


@pytest.mark.parametrize('missing',['permission','geometry','terminal','pin'])
def test_missing_or_unreviewed_data_remains_explicitly_unsupported(missing):
    pdm,cem=routing_panel(90);e=cem.components[0]
    if missing=='permission':e.engineering_contract.mounting.permitted_orientations.state='UNVERIFIED'
    elif missing=='geometry':pdm.components[0].mounting_constraint=None
    elif missing=='terminal':pdm.components[0].terminals[0]['x']+=1
    else:e.component_version_id=None
    reroute_placement(pdm,cem)
    assert not pdm.routes and pdm.validation_results[0].type=='ROUTING'


def test_rotation_preview_uses_exact_server_catalog_and_retains_local_terminals():
    base=document_fixture();pdm,cem=routing_panel()
    e,p=cem.components[0],pdm.components[0]
    e.id=base.snapshots.cem.components[0].id;p.cem_component_id=e.id;p.id=base.snapshots.pdm.components[0].id
    p.zone_name='DIN'
    # This test exercises detached operation preview without recomputing the
    # unrelated historical route fixture; network recompute is tested above.
    base.snapshots.cem.components=[e];base.snapshots.pdm.components=[p]
    base.snapshots.pdm.mounting_plate_z=20;base.snapshots.pdm.rails=[]
    base=rehash(base)
    row=dict(engineering_contract=e.engineering_contract.model_dump(mode='json'),width=20,height=40,depth=40)
    choices=EngineeringChoices(components={e.component_version_id:row})
    result=preview_operations(base,physical_request(base,rotation=90),choices)
    assert result.candidate.snapshots.pdm.components[0].rotation_deg==90
    assert result.candidate.snapshots.pdm.components[0].terminals==p.terminals
    assert result.dirty_stages==['routes','cad','physical_validation']
    assert base.snapshots.pdm.components[0].rotation_deg==0
    with pytest.raises(DesignError,match='catalog evidence'):
        preview_operations(base,physical_request(base,rotation=90))


def test_global_catalog_angles_do_not_qualify_a_rotated_din_clip_axis():
    pdm,cem=routing_panel(90);electrical=cem.components[0]
    electrical.mounting='DIN';option=electrical.engineering_contract.mounting.permitted_mountings.value[0]
    option.code='DIN';option.geometry.value.constraint.interface='DIN'
    pdm.components[0].mounting_constraint=option.geometry.value.constraint
    assert permitted_rotations(electrical,pdm.components[0])==(0,)
    reroute_placement(pdm,cem)
    assert not pdm.routes and pdm.validation_results[0].type=='ROUTING'


def test_fractional_rotated_terminal_anchor_is_not_quantized_to_the_search_grid():
    from types import SimpleNamespace
    from app.algorithms.duct_routing import DuctRouter
    from app.services.validation_engine import ValidationEngine
    pdm,cem=routing_panel(90)
    pdm.components[0].terminals[0]['x']=10.123456
    cem.components[0].terminals[0]['x']=10.123456
    cem.components[0].engineering_contract.terminals[0].position.value.x=10.123456
    pdm.routes=DuctRouter().route_layout(SimpleNamespace(components=pdm.components),cem.nets,
        pdm.enclosure_width,pdm.enclosure_height,pdm.enclosure_depth,ducts=pdm.ducts)
    assert tuple(pdm.routes[0].waypoints[0].model_dump().values())==terminal_anchor(pdm.components[0],'OUT')
    assert not ValidationEngine().validate_pdm(pdm,cem)
    pdm.routes[0].waypoints[0].y+=.0001
    assert any(v.type=='TERMINAL' for v in ValidationEngine().validate_pdm(pdm,cem))


def test_nominal_zero_cannot_override_an_explicit_reviewed_catalog_exclusion():
    from app.services.validation_engine import ValidationEngine
    pdm,cem=routing_panel(0)
    permission=cem.components[0].engineering_contract.mounting.permitted_orientations
    permission.value=[o for o in permission.value if o.z!=0]
    assert any(v.type=='ORIENTATION' for v in ValidationEngine().validate_pdm(pdm,cem))
    reroute_placement(pdm,cem)
    assert not pdm.routes and 'explicitly excluded' in pdm.validation_results[0].message
