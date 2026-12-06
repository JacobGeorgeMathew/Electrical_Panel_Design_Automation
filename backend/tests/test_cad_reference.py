"""Non-native checks for the bounded P0-T05 coupon; no kernel pass is implied."""
import math
import json
import sys
import os
from pathlib import Path
from unittest.mock import patch

import pytest

from app.services.cad_engine import CADEngine
from app.services.design_errors import DesignError
from tests.fixtures.cad_reference.spike import inspect_reference, load_reference, native, run_child


def test_cad_coupon_independent_bounds_offsets_units_and_identities():
    reference, pdm, primitives, script, result = inspect_reference()
    assert result['native_cad'] == 'NOT_RUN'
    assert len(primitives) == reference['independent_expectations']['rendered_solid_count']
    # Sampled fillet must remain distinguishable from an analytic circular arc.
    ideal = reference['independent_expectations']['ideal_circular_centerline_length_mm']
    assert 0 < ideal-pdm.routes[0].geometry.centerline_length_mm < 0.02


def test_cad_coupon_trunk_and_terminal_mapping_are_independent_of_export():
    reference, pdm = load_reference()
    component, route, duct = pdm.components[0], pdm.routes[0], pdm.ducts[0]
    terminal = component.terminals[0]
    angle = math.radians(component.rotation_deg)
    x, y = terminal['x']-component.width/2, terminal['y']-component.height/2
    endpoint = (component.position.x+component.width/2+x*math.cos(angle)-y*math.sin(angle),
                component.position.y+component.height/2+x*math.sin(angle)+y*math.cos(angle),
                component.position.z+terminal['z'])
    assert endpoint == pytest.approx(reference['independent_expectations']['wire_terminal_endpoints_mm'][0])
    geometry = route.geometry
    radius = route.wire_diameter_mm/2
    trunk = geometry.centerline[geometry.duct_entry_index:geometry.duct_exit_index+1]
    assert len(trunk) >= 2
    for p in trunk:
        assert duct.x+duct.wall_mm+radius <= p.x <= duct.x+duct.width-duct.wall_mm-radius
        assert duct.y+duct.wall_mm+radius <= p.y <= duct.y+duct.height-duct.wall_mm-radius
        assert duct.z+duct.wall_mm+radius <= p.z <= duct.z+duct.depth-duct.wall_mm-radius
    assert route.conductor_id == 'CONN-REFERENCE'
    assert geometry.route_id == route.id and geometry.cad_object_id == 'CAD-'+route.id


def test_cad_coupon_cannot_export_a_missing_or_failed_wire_geometry():
    _, pdm = load_reference()
    for replacement in (None, pdm.routes[0].geometry.model_copy(update={'status': 'UNRESOLVED'})):
        pdm.routes[0].geometry = replacement
        with pytest.raises(DesignError) as failure:
            CADEngine().export_freecad_script(pdm)
        assert failure.value.code == 'WIRE_GEOMETRY_UNVALIDATED'


def test_native_evidence_directory_cannot_overwrite_a_prior_run(tmp_path):
    sentinel = tmp_path / 'panel_model.step'
    sentinel.write_bytes(b'prior evidence')
    with pytest.raises(FileExistsError):
        native(sys.executable, tmp_path)
    assert sentinel.read_bytes() == b'prior evidence'


def test_failed_child_retains_logs_and_process_evidence(tmp_path):
    # Python rejects FreeCAD's CLI options: exercise a real failed subprocess.
    with pytest.raises(RuntimeError, match='export: exit'):
        run_child(sys.executable, 'export', tmp_path)
    report = json.loads((tmp_path / 'export.process.json').read_text())
    assert report['exit_code'] != 0
    assert report['cwd'] == str(tmp_path)
    assert report['process_wall_ms'] > 0
    assert (tmp_path / 'export.stdout.log').exists()
    assert (tmp_path / 'export.stderr.log').read_bytes()


@pytest.mark.parametrize('kind', ['BOX', 'CYLINDER'])
@pytest.mark.parametrize('axis', ['identity', 'x', 'z'])
def test_native_exporter_centre_pivot(kind, axis, tmp_path):
    """Opt-in native regression, with expected bounds independent of FreeCAD."""
    runtime = os.environ.get('PANEL_CAD_REFERENCE_RUNTIME')
    if not runtime:
        pytest.skip('Pinned native reference runtime not requested')
    root = os.environ.get('PANEL_CAD_REFERENCE_EVIDENCE')
    scratch = Path(root).resolve() / (kind + '-' + axis) if root else tmp_path / 'native'
    scratch.mkdir(parents=True, exist_ok=False)
    _, pdm = load_reference()
    pdm.routes = []
    s = math.sqrt(.5)
    quaternion = {'identity': [0, 0, 0, 1], 'x': [s, 0, 0, s], 'z': [0, 0, s, s]}[axis]
    primitive = dict(id='PIVOT', type=kind, position=dict(x=90, y=120, z=30),
                     dimensions=dict(width=20, height=40, depth=30), radius=4, height=14,
                     rotation_xyzw=quaternion)
    extents = ({'identity': [10, 20, 15], 'x': [10, 15, 20], 'z': [20, 10, 15]} if kind == 'BOX'
               else {'identity': [4, 4, 7], 'x': [4, 7, 4], 'z': [4, 4, 7]})[axis]
    expected = [v-e for v, e in zip([90, 120, 30], extents)] + [v+e for v, e in zip([90, 120, 30], extents)]
    with patch.object(CADEngine, 'generate_parametric_geometry', return_value={'primitives': [primitive]}):
        script = CADEngine().export_freecad_script(pdm)
    (scratch / 'existing-export.py').write_text(script)
    (scratch / 'expected.json').write_text(json.dumps({'bounds_mm': expected, 'primitive': primitive}, indent=2))
    launcher = str(Path(runtime) / 'squashfs-root/AppRun')
    before = run_child(launcher, 'export', scratch, ['freecadcmd'])
    after = run_child(launcher, 'reopen', scratch, ['freecadcmd'])
    assert before['pid'] != after['pid']
    for report in (before, after):
        assert report['bounds_mm'] == pytest.approx(expected, abs=.05)
        assert report['valid'] and report['solid_count'] == 1 and report['step_units_mm']
    volume = 20*40*30 if kind == 'BOX' else math.pi*4**2*14
    assert before['volume_mm3'] == pytest.approx(volume, rel=1e-6)
    assert after['volume_mm3'] == pytest.approx(volume, rel=1e-6)


def test_old_queued_python_job_cannot_use_changed_exporter():
    from app.jobs.worker import export_cad, WorkerFailure
    _, pdm = load_reference()
    with pytest.raises(WorkerFailure) as error:
        export_cad({'format': 'PY', 'pdm': pdm.model_dump()})
    assert error.value.code == 'GENERATOR_VERSION_UNAVAILABLE'
