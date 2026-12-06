"""Local geometry reuse must never retain envelopes across physical edits."""
import pytest

from app.algorithms.jps_theta_star import JPSThetaStarRouter
from app.models.pdm import Position3D
from app.services.wire_geometry import build_wire_geometry
from tests.fixtures.cad_reference.spike import load_reference


def test_sweep_rechecks_changed_obstacles_between_calls():
    _, pdm = load_reference()
    route = pdm.routes[0]
    expected = build_wire_geometry(route, pdm)
    obstacle = pdm.components[0].model_copy(deep=True)
    obstacle.id = 'PDM-OBSTACLE'
    obstacle.cem_component_id = 'OBSTACLE'
    obstacle.position = Position3D(x=150,y=170,z=25)
    obstacle.width,obstacle.height,obstacle.depth,obstacle.rotation_deg = 20,20,10,0
    pdm.components.append(obstacle)
    with pytest.raises(ValueError,match='intersects component OBSTACLE'):
        build_wire_geometry(route,pdm)
    obstacle.position.x=200
    assert build_wire_geometry(route,pdm)==expected


def test_segment_check_rebuilds_footprints_after_a_move():
    _, pdm = load_reference()
    obstacle = pdm.components[0]
    obstacle.rotation_deg=0
    obstacle.position=Position3D(x=100,y=100,z=20)
    obstacle.width,obstacle.height=20,20
    router=JPSThetaStarRouter()
    points=[(50,50,30),(200,50,30),(200,200,30)]
    def clear():return router._route_is_clear(points,[obstacle],None,None,300,400,150)
    assert clear()
    obstacle.position.y=40
    assert not clear()
    obstacle.position.y=100
    assert clear()
