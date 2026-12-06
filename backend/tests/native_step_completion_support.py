"""Opt-in P5 attempt-02 diagnosis; explicit fixtures, no routing/policy mutation."""
import argparse
import hashlib
import json
import math
from pathlib import Path
import time

from tests.design_baseline_support import engine

ROOT = Path(__file__).resolve().parents[2]


def export_frozen_only(inputs):
    """Trusted test worker: fail if export tries to derive/reroute inputs."""
    from app.algorithms.duct_routing import DuctRouter
    from app.services.orchestrator import DesignOrchestrator
    from app.services.cad_engine import CADEngine
    from app.geometry import panel_features
    from app.jobs.worker import export_cad
    from app.geometry import step_export
    import os
    def forbidden(*args,**kwargs):raise AssertionError('Export attempted input regeneration')
    DuctRouter.route_layout=forbidden
    DesignOrchestrator.generate_design=forbidden
    CADEngine.generate_parametric_geometry=forbidden
    panel_features.panel_assembly=forbidden
    panel_features.saved_wire_segments=forbidden
    compare=step_export.compare_reopened
    def reviewed(assembly,exported,reopened,step):
        try:return compare(assembly,exported,reopened,step)
        except Exception:
            retain=os.environ.get('PANEL_STEP_COMPLETION_EVIDENCE')
            if retain:
                directory=Path(retain)
                for name,value in [('failed-export.json',exported),('failed-reopen.json',reopened)]:
                    with (directory/name).open('x') as stream:json.dump(value,stream,indent=2)
                with (directory/'failed.step').open('xb') as stream:stream.write(step)
            raise
    step_export.compare_reopened=reviewed
    return export_cad(inputs)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def preserved_inputs():
    previous = ROOT/'planning/task_reports/P5-T00'
    paths = [previous/'attempt-01.md', *sorted((previous/'evidence-attempt-01').rglob('*'))]
    paths += [ROOT/name for name in (
        'backend/app/algorithms/duct_routing.py', 'backend/app/algorithms/jps_theta_star.py',
        'backend/app/services/wire_geometry.py', 'backend/app/services/project_service.py',
        'backend/app/geometry/native_worker.py', 'backend/app/geometry/step_export.py',
        'planning/development_lifecycle.json')]
    return {str(p.relative_to(ROOT)): sha(p) for p in paths if p.is_file()}


def wire_summary(route):
    geometry = route['geometry']
    radius = route['wire_diameter_mm']/2
    radii = geometry['bend_radii_mm']
    # Independently estimate curvature from the retained sampled points.
    points = [tuple(p[k] for k in ('x','y','z')) for p in geometry['centerline']]
    circumradii = []
    for a,b,c in zip(points,points[1:],points[2:]):
        u,v = [b[k]-a[k] for k in range(3)],[c[k]-b[k] for k in range(3)]
        cross = (u[1]*v[2]-u[2]*v[1],u[2]*v[0]-u[0]*v[2],u[0]*v[1]-u[1]*v[0])
        area2 = math.sqrt(sum(x*x for x in cross))
        if area2 > 1e-9:
            circumradii.append(math.dist(a,b)*math.dist(b,c)*math.dist(a,c)/(2*area2))
    minimum = min(circumradii,default=None)
    return dict(route_id=route['id'], wire_radius_mm=radius,
        declared_minimum_bend_mm=route['minimum_bend_radius_mm'],
        recorded_minimum_bend_mm=min(radii,default=None), sampled_minimum_radius_mm=minimum,
        native_supported=minimum is None or minimum > radius+1e-7,
        routing_algorithm=route['routing_algorithm'], geometry_status=geometry['status'],
        unresolved_checks=[c['type'] for c in geometry['checks'] if c['status']=='UNRESOLVED'])


def diagnose(output):
    output = Path(output).resolve()
    output.mkdir(parents=True,exist_ok=False)
    preservation = preserved_inputs()
    (output/'preservation.json').write_text(json.dumps(preservation,indent=2)+'\n')
    cases = [(phases,rating,feeders,None) for phases in (3,1) for rating in (100,250) for feeders in (1,4,12)]
    cases += [(3,100,4,'ENC_1000_1200_300'),(3,250,4,'ENC_1000_1200_300')]
    results = []
    for number,(phases,rating,feeders,enclosure) in enumerate(cases):
        started = time.perf_counter()
        case = dict(id=f'P5-02-{number}',project_id=f'P5-02-{number}',num_feeders=feeders)
        values = dict(phases=phases,supply_voltage=415 if phases==3 else 230,incomer_rating=rating)
        observation = dict(case=case,requirements=values,fixed_enclosure=enclosure)
        try:
            package = engine(case,fixed_enclosure=enclosure).generate_design(case['project_id'],
                requirement_overrides=values,persist_requirements=False)
            routes = [wire_summary(r) for r in package['pdm']['routes']]
            unsupported = [r for r in routes if not r['native_supported']]
            observation.update(status='GENERATED',components=len(package['pdm']['components']),
                routes=len(routes),physical_violations=package['pdm']['validation_results'],
                all_native_supported=not unsupported,wire_summaries=routes)
            if unsupported:
                first = next(r for r in package['pdm']['routes'] if r['id']==unsupported[0]['route_id'])
                observation['first_unsupported_waypoints_mm'] = first['waypoints']
            else:
                (output/(case['id']+'-package.json')).write_text(json.dumps(package,indent=2)+'\n')
        except Exception as error:
            observation.update(status='GENERATION_FAILED',error_code=getattr(error,'code',type(error).__name__),
                               error_message=str(error))
        observation['elapsed_ms'] = (time.perf_counter()-started)*1000
        results.append(observation)
        (output/(case['id']+'.json')).write_text(json.dumps(observation,indent=2)+'\n')
        print(json.dumps({k:observation[k] for k in ('case','status','all_native_supported','components','routes','error_code')
                          if k in observation}),flush=True)
    result=dict(cases=results,generated=sum(r['status']=='GENERATED' for r in results),
                supported=[r['case']['id'] for r in results if r.get('all_native_supported')],
                upstream_or_policy_modified=False)
    (output/'summary.json').write_text(json.dumps(result,indent=2)+'\n')
    assert preserved_inputs()==preservation,'Attempt-01 or inspected input changed during diagnosis'
    return result


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',required=True)
    args=parser.parse_args()
    diagnose(args.output)
