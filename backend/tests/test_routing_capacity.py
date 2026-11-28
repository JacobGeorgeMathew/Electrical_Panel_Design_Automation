"""Synthetic exact-boundary and infeasibility cases, not engineering sign-off."""
import math
from types import SimpleNamespace

import pytest

from app.algorithms.routing_constraints import reviewed_plan,check_duct_capacity
from app.models.catalog_engineering import EngineeringCatalogContract
from app.models.cem import ConductorCatalogReference
from app.models.pdm import DuctCapacityContract
from app.services.physical_routing import reroute_placement
from app.services.wire_geometry import circular_centerline
from tests.test_locked_placement import board


def strict_board():
    p,c=board();p.components[1].position.y=200
    def value(payload):return dict(state='REVIEWED',value=payload,evidence_ids=['test'])
    data=c.components[0].engineering_contract.model_dump(mode='json')
    data['conductor']=dict(material=value('COPPER'),construction=value('CLASS5'),insulation=value('PVC'),
        cross_section=value(dict(value=2.5,unit='mm2')),outside_diameter=value(dict(value=4.,unit='mm')),
        minimum_bend_radius=value(dict(value=.1,unit='mm')),bend_conditions=value('Synthetic fixed installation only'))
    for component in c.components:
        payload=component.engineering_contract.model_dump(mode='json')
        payload['terminals'][0]['capacities']=value([dict(conductor_material='COPPER',conductor_class='CLASS5',
            termination='FERRULE',conductor_count=1,minimum_cross_section=dict(value=2.5),
            maximum_cross_section=dict(value=2.5),current=dict(value=1.),conditions='Synthetic test only')])
        component.engineering_contract=EngineeringCatalogContract.model_validate(payload)
    conn=c.connections[0]
    conn.conductor_catalog=ConductorCatalogReference(component_version_id='synthetic-conductor-version',
        engineering=EngineeringCatalogContract.model_validate(data))
    conn.conductor_material='COPPER';conn.cross_section_mm2=2.5;conn.insulation_diameter_mm=4
    conn.minimum_bend_radius_mm=.1;conn.conductor_class='CLASS5';conn.insulation_type='PVC';conn.termination='FERRULE';conn.design_current_a=1
    # Nets and canonical connection membership must carry the same exact values.
    c.nets[0].connections=[conn]
    duct=p.ducts[0];duct.component_version_id='synthetic-duct-version'
    duct.capacity_contract=DuctCapacityContract.model_validate(dict(component_version_id='synthetic-duct-version',
        section=value(dict(internal_width_mm=36.,internal_depth_mm=56.,maximum_fill_pct=40.,
            minimum_wire_separation_mm=.5,permitted_class_groups=[['PE']])),evidence=data['evidence']))
    p.construction['routing_policy']='reviewed-v1'
    return p,c


def test_data_backed_active_duct_routing_preserves_endpoint_and_conductor_ids():
    p,c=strict_board();reroute_placement(p,c)
    assert p.validation_results==[]
    assert len(p.routes)==1
    route=p.routes[0]
    assert route.routing_algorithm=='duct-Manhattan-A*/data-v1'
    assert route.conductor_id=='C1' and route.id=='ROUTE-C1'
    assert (route.from_component,route.from_terminal,route.to_component,route.to_terminal)==('A','OUT','B','OUT')
    assert route.wire_diameter_mm==4 and route.dimension_source=='catalog'
    assert route.routing_config['conductor_component_version_id']=='synthetic-conductor-version'
    assert route.geometry is not None and route.geometry.status=='PASS'
    assert route.status=='UNRESOLVED'  # Wire-to-wire fan-out is not qualified by shelf packing.
    assert all(radius>=route.wire_diameter_mm/2+.03 for radius in route.geometry.bend_radii_mm)


def test_exact_capacity_and_just_over_boundary_use_unrounded_wire_area():
    p,c=strict_board();d=p.ducts[0]
    route=SimpleNamespace(wire_diameter_mm=4,duct_ids=[d.id],wire_class='PE')
    section=d.capacity_contract.section.value
    exact=100*math.pi*4/(36*56);section.maximum_fill_pct=exact
    assert check_duct_capacity(d,[route])[1]==pytest.approx(exact,abs=1e-12)
    route.wire_diameter_mm+=.000001
    with pytest.raises(ValueError,match='fill capacity'):check_duct_capacity(d,[route])


def test_bend_boundary_and_infeasible_radius():
    _,radii=circular_centerline([(0,0,0),(100,0,0),(100,100,0)],minimum_radius=45)
    assert radii==[45]
    with pytest.raises(ValueError,match='cannot fit'):
        circular_centerline([(0,0,0),(100,0,0),(100,100,0)],minimum_radius=45.000001)


@pytest.mark.parametrize('fault',['missing-conductor','wrong-diameter','unreviewed-duct','wrong-duct-version','wrong-wall','missing-clamp','current','count','segregation'])
def test_missing_data_unresolved_and_infeasible_clamp_and_segregation_fail_explicitly(fault):
    p,c=strict_board();conn=c.connections[0]
    if fault=='missing-conductor':conn.conductor_catalog=None
    elif fault=='wrong-diameter':conn.insulation_diameter_mm=None
    elif fault=='unreviewed-duct':p.ducts[0].capacity_contract.section.state='UNVERIFIED'
    elif fault=='wrong-duct-version':p.ducts[0].component_version_id='other-version'
    elif fault=='wrong-wall':p.ducts[0].capacity_contract.section.value.wall_mm=3
    elif fault=='missing-clamp':c.components[0].engineering_contract.terminals[0].capacities.state='UNVERIFIED'
    elif fault=='current':conn.design_current_a=1.000001
    elif fault=='count':
        duplicate=conn.model_copy(deep=True);duplicate.id='C2';c.connections.append(duplicate);c.nets[0].connections.append(duplicate)
    else:p.ducts[0].capacity_contract.section.value.permitted_class_groups=[['POWER'],['CONTROL']]
    reroute_placement(p,c)
    assert not p.routes and p.validation_results
    if fault in ('missing-conductor','wrong-diameter','unreviewed-duct','wrong-duct-version','missing-clamp'):
        assert 'UNRESOLVED' in p.validation_results[0].message


def test_disconnected_network_fails_without_free_air_fallback():
    p,c=strict_board();p.ducts[0].height=80
    other=p.ducts[0].model_copy(deep=True);other.id='D2';other.y=210;other.height=70
    p.ducts.append(other)
    reroute_placement(p,c)
    assert not p.routes and p.validation_results
    assert 'disconnected or blocked' in p.validation_results[0].message


def test_obstructed_reviewed_trunk_cannot_fall_back_to_free_air():
    p,c=strict_board()
    wall=p.components[0].model_copy(deep=True);wall.id='PDM-WALL';wall.cem_component_id='WALL'
    wall.position.x=0;wall.position.y=180;wall.width=400;wall.height=10
    electrical=c.components[0].model_copy(deep=True);electrical.id='WALL';electrical.width=400;electrical.height=10
    p.components.append(wall);c.components.append(electrical)
    reroute_placement(p,c)
    assert not p.routes and p.validation_results[0].type=='ROUTING'


def test_shelf_capacity_uses_dimensions_instead_of_56_conductor_lane_limit():
    p,c=strict_board();conn=c.connections[0]
    # Isolate the packing calculation from clamp count: one terminal per wire.
    from app.algorithms.routing_constraints import reviewed_plan
    for component in c.components:
        template=component.engineering_contract.terminals[0]
        component.engineering_contract.terminals=[template.model_copy(deep=True,update={'id':f'T{i}'}) for i in range(60)]
    for physical in p.components:physical.terminals=[dict(id=f'T{i}',x=10.,y=40.,z=20.) for i in range(60)]
    wires=[]
    for i in range(60):
        wire=conn.model_copy(deep=True);wire.id=f'C{i}';wire.from_terminal=f'T{i}';wire.to_terminal=f'T{i}'
        wire.insulation_diameter_mm=1;wire.conductor_catalog.engineering.conductor.outside_diameter.value.value=1
        wires.append(wire)
    c.connections=wires;c.nets[0].connections=wires
    plan=reviewed_plan(SimpleNamespace(components=p.components),c.nets,p.ducts,c)
    assert len(plan['slots'])==60


def physical_catalog_packet():
    from copy import deepcopy
    from uuid import uuid4
    from tests.test_catalog_quality import complete_record,packet
    sample=packet();sample['sample_id']='SYNTHETIC-PHYSICAL-'+uuid4().hex
    cabinet=complete_record();cabinet.update(code='SYNTHETIC-CABINET-'+uuid4().hex,category='ENCLOSURE',component_kind='MECHANICAL',runtime_role='ENCLOSURE')
    cabinet['geometry']['value']={k:dict(value=v,unit='mm') for k,v in [('width',600),('height',800),('depth',250)]}
    cabinet['engineering_contract']['enclosure']=dict(state='REVIEWED',evidence_ids=['synthetic-source'],value=dict(
        mounting_plate_width=550.,mounting_plate_height=740.,mounting_plate_offset_x=25.,mounting_plate_offset_y=30.,
        mounting_plate_offset_z=20.,ip_rating='IP54',max_thermal_dissipation=100.,
        zones=[dict(name='GENERAL',x_min=25,x_max=575,y_min=30,y_max=770,z_min=20,z_max=245)]))
    duct=complete_record();duct.update(code='SYNTHETIC-DUCT-'+uuid4().hex,category='WIRE_DUCT',component_kind='MECHANICAL',runtime_role='HARDWARE')
    duct['geometry']['value']={k:dict(value=v,unit='mm') for k,v in [('width',40),('height',1000),('depth',60)]}
    duct['engineering_contract']['duct']=dict(state='REVIEWED',evidence_ids=['synthetic-source'],value=dict(
        internal_width_mm=36.,internal_depth_mm=56.,wall_mm=2.,maximum_fill_pct=40.,minimum_wire_separation_mm=.5,permitted_class_groups=[['POWER','PE']]))
    conductor=complete_record();conductor.update(code='SYNTHETIC-WIRE-'+uuid4().hex,category='WIRE',runtime_role='CONDUCTOR')
    sample['records']=[cabinet,duct,conductor]
    return sample


def test_reviewed_physical_roles_and_frame_bounds_are_schema_checked():
    from pydantic import ValidationError
    from app.persistence.import_reviewed import ReviewedCatalogSample
    sample=physical_catalog_packet()
    assert ReviewedCatalogSample.model_validate(sample).records[0].runtime_role=='ENCLOSURE'
    sample['records'][0]['engineering_contract']['enclosure']['value']['mounting_plate_width']=600
    with pytest.raises(ValidationError,match='frame exceeds'):ReviewedCatalogSample.model_validate(sample)


def test_reviewed_import_supplies_runtime_enclosures_duct_capacity_and_conductors(postgres_database,tmp_path):
    from app.persistence.import_reviewed import import_reviewed_catalog
    from app.persistence.repositories import CatalogRepository
    from app.persistence.assets import AssetStore
    from app.models.pdm import EnclosureSpec
    from app.persistence.manage import initialize
    from tests.test_design_document_storage import isolated_database
    from tests.test_catalog_quality import approved,write_packet
    sample=physical_catalog_packet()
    # Runtime-eligible catalog fixtures must not alter later tests' candidate
    # sets. Own a nested disposable database instead of polluting the session DB.
    with isolated_database(postgres_database.settings) as database:
        initialize(database)
        import_reviewed_catalog(database,write_packet(tmp_path,approved(sample)))
        with database.sessions() as session:
            catalog=CatalogRepository(session,AssetStore(database.settings.asset_root))
            cabinet=next(r for r in catalog.enclosures() if r['id']==sample['records'][0]['code'])
            duct=next(r for r in catalog.hardware_catalog() if r['code']==sample['records'][1]['code'])
            conductor=next(r for r in catalog.engine_catalog() if r['id']==sample['records'][2]['code'])
    enclosure=EnclosureSpec.model_validate(cabinet)
    assert (enclosure.mounting_plate_offset_x,enclosure.mounting_plate_width)==(25,550)
    capacity=DuctCapacityContract.model_validate(duct['specification']['parameters']['capacity_contract'])
    assert capacity.component_version_id==duct['component_version_id']
    assert capacity.section.value.internal_width_mm==36 and capacity.section.value.maximum_fill_pct==40
    assert conductor['engineering_contract']['conductor']['outside_diameter']['state']=='REVIEWED'
