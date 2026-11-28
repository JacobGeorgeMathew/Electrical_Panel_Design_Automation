"""Shared synthetic geometry contract. No manufacturer applicability implied."""
import json
from pathlib import Path

import pytest

from app.geometry.transforms import component_bounds, component_corners, local_to_enclosure, terminal_anchor
from app.models.pdm import (AccessEnvelope, DINRail, MountingConstraint, PhysicalComponent,
                            PhysicalDesignModel, Position3D)
from app.services.panel_geometry import placed_component_geometry
from app.services.validation_engine import ValidationEngine

FIXTURE = json.loads((Path(__file__).parent/'fixtures/geometry_transforms/orthogonal-v1.json').read_text())


def component(angle=0):
    return PhysicalComponent(id='PDM-A', cem_component_id='A', name='Synthetic', category='TEST',
        position=FIXTURE['position'], **FIXTURE['dimensions'], terminals=[FIXTURE['terminal']],
        rotation_deg=angle, zone_name='GENERAL', heat_loss_watts=0, cad_model='')


def panel(part):
    return PhysicalDesignModel(id='P', project_id='P', panel_id='P', enclosure_id='E',
        enclosure_width=400,enclosure_height=500,enclosure_depth=200,ip_rating='IP54',
        mounting_plate_x=25,mounting_plate_y=30,mounting_plate_z=20,
        mounting_plate_width=350,mounting_plate_height=440,components=[part])


def kinds(pdm):
    return {v.type for v in ValidationEngine().validate_pdm(pdm)}


@pytest.mark.parametrize('case', FIXTURE['cases'])
def test_shared_corners_anchors_and_cad(case):
    c=component(case['rotation_deg'])
    for actual, expected in zip(component_corners(c),case['corners']):
        assert actual == pytest.approx(expected,abs=FIXTURE['tolerance_mm'])
    assert terminal_anchor(c,'T1') == pytest.approx(case['anchor'],abs=FIXTURE['tolerance_mm'])
    c.geometry=[dict(id='anchor',position=FIXTURE['terminal'],type='BOX')]
    assert tuple(placed_component_geometry(c)[0]['position'].values()) == pytest.approx(case['anchor'],abs=FIXTURE['tolerance_mm'])


@pytest.mark.parametrize('angle', FIXTURE['rejected_angles']+[True,float('nan'),float('inf')])
def test_unknown_orientations_are_rejected_by_transform_validator_and_cad(angle):
    c=component(angle)
    # Pydantic normalizes True into 1.0, which remains an unsupported angle.
    with pytest.raises(ValueError): component_corners(c)
    with pytest.raises(ValueError): placed_component_geometry(c)
    assert 'ORIENTATION' in kinds(panel(c))


@pytest.mark.parametrize('angle', [-90,0,90,180])
def test_boundary_contact_overlap_and_mounting_offsets(angle):
    c=component(angle)
    p=panel(c)
    lo,hi=component_bounds(c)
    c.position.x+=25-lo[0]
    assert not kinds(p)
    c.position.x-=.001
    assert 'BOUNDARY' in kinds(p)
    c.position.x+=.001
    b=c.model_copy(deep=True)
    b.id='PDM-B';b.cem_component_id='B'
    lo,hi=component_bounds(c)
    b.position.x+=hi[0]-lo[0]
    p.components.append(b)
    assert kinds(p)=={'CLEARANCE'}
    b.position.x+=p.validation_policy.plate_clearance_mm
    assert not kinds(p)
    b.position.x-=p.validation_policy.plate_clearance_mm+.01
    assert 'OVERLAP' in kinds(p)
    p.components.pop()
    c.mounting_constraint=MountingConstraint(interface='DIN',local_anchor=Position3D(x=10,y=20,z=0),
        support_offset_y_mm=17.5,support_offset_z_mm=2)
    c.rail_id='R'
    anchor=local_to_enclosure(c,(10,20,0))
    p.rails=[DINRail(id='R',label='R',x=25,y=anchor[1]-17.5,z=anchor[2]-7.5-2,length=350)]
    assert not kinds(p)
    p.rails[0].y+=.001
    assert kinds(p)=={'MOUNTING'}
    p.rails[0].y-=.001
    p.rails[0].profile_height=45
    assert kinds(p)=={'MOUNTING'}
    p.rails[0].profile_height=35
    assert not kinds(p)
    p.rails=[]
    assert kinds(p)=={'MOUNTING'}


@pytest.mark.parametrize('angle', [-90,0,90,180])
def test_depth_plate_and_accessibility_are_independent(angle):
    c=component(angle);p=panel(c)
    c.position.z=20
    c.mounting_constraint=MountingConstraint(interface='PLATE',local_anchor=Position3D(x=0,y=0,z=0))
    c.access_envelopes=[AccessEnvelope(local_min=Position3D(x=0,y=0,z=60),local_max=Position3D(x=20,y=40,z=80))]
    assert not kinds(p)
    blocker=c.model_copy(deep=True)
    blocker.id='PDM-B';blocker.cem_component_id='B';blocker.position.z=80
    blocker.mounting_constraint=None;blocker.access_envelopes=None
    # XY footprints overlap by policy even when depth differs; access check is
    # independently three-dimensional and permits exact face contact at z=100.
    p.components.append(blocker)
    assert 'ACCESSIBILITY' in kinds(p)
    blocker.position.z=100
    assert 'ACCESSIBILITY' not in kinds(p)
    p.components.pop()
    c.position.z=19.99
    assert {'BOUNDARY','MOUNTING'} <= kinds(p)
    c.position.z=135.01
    assert 'BOUNDARY' in kinds(p) and 'ACCESSIBILITY' in kinds(p)


@pytest.mark.parametrize('point', [(None,1,2),(True,1,2),('1',2,3),(float('inf'),0,0)])
def test_terminal_coordinates_are_strict(point):
    with pytest.raises(ValueError): local_to_enclosure(component(),point)
