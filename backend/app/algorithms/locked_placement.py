"""Bounded CP-SAT optimization within an existing reviewed cabinet assembly.

Infrastructure, orientation and Z remain fixed. X/Y use a 0.001 mm integer
resolution. All locks, zones, clearances and access volumes are hard constraints;
wire/heat terms rank feasible arrangements only. No routing occurs here.
"""
import math

from app.algorithms.cp_sat_placement import LayoutResult
from app.geometry.permissions import permitted_rotations
from app.geometry.transforms import component_bounds, bounds_of, transformed_box, local_to_enclosure
from app.services.validation_engine import ValidationEngine


def solve_existing(pdm,cem,config,locked_ids=()):
    def failure(status,message):return LayoutResult(False,status,message)
    try:
        from ortools.sat.python import cp_model
    except ImportError:
        return failure('UNRESOLVED','CP-SAT is unavailable.')
    parts={c.cem_component_id:c for c in pdm.components}
    electrical={c.id:c for c in cem.components}
    locks=set(locked_ids)|{c.cem_component_id for c in pdm.components if c.placement_locked}
    if (len(parts)!=len(pdm.components) or len(electrical)!=len(cem.components)
            or set(parts)!=set(electrical) or not locks.issubset(parts)):
        return failure('INFEASIBLE','Component identities or hard lock references are inconsistent.')
    if any(c.rotation_deg not in permitted_rotations(electrical[key],c) for key,c in parts.items()):
        return failure('UNRESOLVED','Reviewed mounting, access, orientation and terminal data are required for optimization.')
    scale=1000
    def number(v):
        if not math.isfinite(v) or abs(v*scale-round(v*scale))>1e-6:
            raise ValueError('Optimization requires finite coordinates representable at 0.001 mm resolution.')
        return round(v*scale)
    try:
        W,H=number(pdm.enclosure_width),number(pdm.enclosure_height)
        m=cp_model.CpModel();rects={};variables={};access={}
        zones={z.name:z for z in pdm.zones};rails={r.id:r for r in pdm.rails}
        for key,c in parts.items():
            lo,hi=component_bounds(c)
            w,h=number(hi[0]-lo[0]),number(hi[1]-lo[1])
            x=m.NewIntVar(0,W,f'x_{key}');y=m.NewIntVar(0,H,f'y_{key}')
            variables[key]=(x,y,lo)
            rects[key]=(x,y,w,h,lo[2],hi[2])
            zone=zones.get(c.zone_name)
            if zone is None:return failure('UNRESOLVED','Every device needs an explicit functional zone.')
            m.Add(x>=number(max(0,pdm.mounting_plate_x,zone.x_min)))
            m.Add(y>=number(max(0,pdm.mounting_plate_y,zone.y_min)))
            m.Add(x+w<=number(min(pdm.enclosure_width,pdm.mounting_plate_x+(pdm.mounting_plate_width or pdm.enclosure_width-2*pdm.mounting_plate_x),zone.x_max)))
            m.Add(y+h<=number(min(pdm.enclosure_height,pdm.mounting_plate_y+(pdm.mounting_plate_height or pdm.enclosure_height-2*pdm.mounting_plate_y),zone.y_max)))
            if lo[2]<max(pdm.mounting_plate_z,zone.z_min) or hi[2]>min(pdm.enclosure_depth-5,zone.z_max):
                m.AddBoolOr([])
            if c.rail_id:
                rail=rails.get(c.rail_id)
                if rail is None or rail.orientation!='HORIZONTAL' or rail.profile_height!=35 or rail.profile_depth!=7.5:
                    return failure('INFEASIBLE','Required horizontal 35/7.5 mm DIN support is absent.')
                m.Add(x>=number(rail.x));m.Add(x+w<=number(rail.x+rail.length))
                point=local_to_enclosure(c,tuple(c.mounting_constraint.local_anchor.model_dump().values()))
                m.Add(y==number(rail.y+c.mounting_constraint.support_offset_y_mm-(point[1]-lo[1])))
                m.Add(x+number(point[0]-lo[0])>=number(rail.x))
                m.Add(x+number(point[0]-lo[0])<=number(rail.x+rail.length))
                if (c.mounting_constraint.interface!='DIN' or abs(point[2]-rail.z-rail.profile_depth-c.mounting_constraint.support_offset_z_mm)>1e-6):m.AddBoolOr([])
            else:
                point=local_to_enclosure(c,tuple(c.mounting_constraint.local_anchor.model_dump().values()))
                if c.mounting_constraint.interface!='PLATE' or abs(point[2]-pdm.mounting_plate_z-c.mounting_constraint.support_offset_z_mm)>1e-6:m.AddBoolOr([])
            if key in locks:
                m.Add(x==number(lo[0]));m.Add(y==number(lo[1]))
            access[key]=[]
            for envelope in c.access_envelopes:
                a,b=bounds_of(transformed_box(c,tuple(envelope.local_min.model_dump().values()),tuple(envelope.local_max.model_dump().values())))
                ax=x+number(a[0]-lo[0]);ay=y+number(a[1]-lo[1]);aw=number(b[0]-a[0]);ah=number(b[1]-a[1])
                if aw<=0 or ah<=0 or a[2]<0 or b[2]>pdm.enclosure_depth:m.AddBoolOr([])
                m.Add(ax>=0);m.Add(ay>=0);m.Add(ax+aw<=W);m.Add(ay+ah<=H)
                access[key].append((ax,ay,aw,ah,a[2],b[2]))

        def separate(a,b,gap=0):
            ax,ay,aw,ah,*_=a;bx,by,bw,bh,*_=b
            flags=[m.NewBoolVar('separation') for _ in range(4)]
            for condition,flag in zip((ax+aw+gap<=bx,bx+bw+gap<=ax,ay+ah+gap<=by,by+bh+gap<=ay),flags):
                m.Add(condition).OnlyEnforceIf(flag)
            m.AddBoolOr(flags)
        keys=list(parts)
        for i,a in enumerate(keys):
            for b in keys[i+1:]:
                ca,cb=parts[a],parts[b]
                clearance=(pdm.validation_policy.din_clearance_mm if ca.rail_id and ca.rail_id==cb.rail_id
                    else 0 if ca.rail_id and cb.rail_id else pdm.validation_policy.plate_clearance_mm)
                separate(rects[a],rects[b],number(clearance))
        obstacles=[(number(d.x),number(d.y),number(d.width),number(d.height),d.z,d.z+d.depth) for d in pdm.ducts]
        for key,rect in rects.items():
            for obstacle in obstacles:separate(rect,obstacle)
            for envelope in access[key]:
                for other in [r for k,r in rects.items() if k!=key]+obstacles:
                    if min(envelope[5],other[5])-max(envelope[4],other[4])>1e-6:separate(envelope,other)
        terms=[]
        for connection in cem.connections:
            if connection.from_component not in rects or connection.to_component not in rects:continue
            a,b=rects[connection.from_component],rects[connection.to_component]
            for axis,bound in ((0,W),(1,H)):
                delta=m.NewIntVar(0,2*bound,'connection_distance')
                m.AddAbsEquality(delta,2*a[axis]+a[axis+2]-2*b[axis]-b[axis+2])
                terms.append(round(1000*config.weights.wire_length)*delta)
        for key,c in parts.items():
            terms.append(round(1000*config.weights.thermal*c.heat_loss_watts)*(H-rects[key][1]))
        if terms:m.Minimize(sum(terms))
        solver=cp_model.CpSolver();solver.parameters.num_workers=1;solver.parameters.random_seed=config.seed
        solver.parameters.max_time_in_seconds=config.solver_time_s
        solver.parameters.max_deterministic_time=config.solver_deterministic_time
        status=solver.Solve(m)
        if status not in (cp_model.OPTIMAL,cp_model.FEASIBLE):return failure(solver.StatusName(status),'Hard placement constraints are infeasible or unresolved within the solver budget.')
        candidate=pdm.model_copy(deep=True);candidate.routes=[]
        for c in candidate.components:
            if c.cem_component_id in locks:continue  # Retain the exact saved pose, including float representation.
            x,y,lo=variables[c.cem_component_id]
            c.position.x+=solver.Value(x)/scale-lo[0];c.position.y+=solver.Value(y)/scale-lo[1]
        violations=ValidationEngine().validate_pdm(candidate,cem.model_copy(update={'nets':[],'connections':[]}))
        if violations:return failure('INFEASIBLE','Independent mounting, depth, clearance or access validation rejected the solution.')
        return LayoutResult(True,solver.StatusName(status),
            'Minimize weighted Manhattan connection distance and heat-height penalty; zones, locks, mounting, access and clearance are hard constraints. Infrastructure, orientations and depth are fixed.',
            candidate.components,candidate.rails,objective=solver.ObjectiveValue(),best_bound=solver.BestObjectiveBound())
    except ValueError as exc:return failure('UNRESOLVED',str(exc))
