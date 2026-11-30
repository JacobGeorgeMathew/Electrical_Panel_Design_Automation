"""Duct-constrained trunks with obstacle-checked terminal leads.

Manhattan A* operates on the physical duct interior, not a soft corridor preference.
Only the terminal lead-ins may leave that network. No unrestricted trunk fallback.
"""
import heapq
import math
import re

from shapely.geometry import LineString, box
from shapely.ops import unary_union

from app.algorithms.jps_theta_star import JPSThetaStarRouter, RoutePlanningError
from app.models.pdm import WireRoute, Waypoint3D


class DuctRouter(JPSThetaStarRouter):
    MAX_CONDUCTORS = 56
    def route_layout(self, layout, nets, enclosure_w, enclosure_h, enclosure_d=0, ducts=None, *, cem=None, reviewed=False):
        from dataclasses import replace
        from app.algorithms.routing_constraints import reviewed_plan
        strict=reviewed or any(c.conductor_catalog is not None for n in nets for c in n.connections) or any(d.capacity_contract is not None for d in ducts or [])
        if strict:
            plan=reviewed_plan(layout,nets,ducts or [],cem)
            worker=DuctRouter(replace(self.cfg,wire_clearance=max(self.cfg.wire_clearance,plan['maximum_diameter']/2)))
            return worker._route_layout(layout,nets,enclosure_w,enclosure_h,enclosure_d,ducts,plan)
        return self._route_layout(layout,nets,enclosure_w,enclosure_h,enclosure_d,ducts)

    def _route_layout(self, layout, nets, enclosure_w, enclosure_h, enclosure_d=0, ducts=None, plan=None):
        if not ducts:
            raise ValueError('Physical wiring ducts are required for duct routing.')
        max_x, max_y = int(enclosure_w/self.grid_size), int(enclosure_h/self.grid_size)
        obstacles = self._build_obstacle_grid(layout.components, enclosure_w, enclosure_h)
        # Union outer footprints first: a T junction has no internal end wall.
        trough = unary_union([box(d.x,d.y,d.x+d.width,d.y+d.height) for d in ducts])
        trough_interior = trough.buffer(-3)
        network = trough.buffer(-plan['margin'] if plan else -17)
        if plan and (network.is_empty or network.geom_type!='Polygon'):
            raise ValueError('Physical wiring duct network is disconnected or blocked.')
        from shapely.geometry import Point
        allowed = {(x,y) for x in range(max_x+1) for y in range(max_y+1)
                   if (x,y) not in obstacles and network.covers(Point(x*self.grid_size,y*self.grid_size))}
        blocked = {(x,y) for x in range(max_x+1) for y in range(max_y+1)}-allowed
        components={c.cem_component_id:c for c in layout.components}
        lead_cache={}
        trunk_cache={}
        routes=[]
        duct_z=(next(iter(plan['slots'].values()))[1] if plan and plan['slots'] else
            ducts[0].z+ducts[0].wall_mm+min(11, (ducts[0].depth-2*ducts[0].wall_mm)/2))

        def lead(component_id, terminal_id):
            key=(component_id,terminal_id)
            if key in lead_cache: return lead_cache[key]
            comp=components.get(component_id)
            if comp is None and (component_id,terminal_id)!=('PANEL_ROOT','EARTH_STUD'):
                raise ValueError('Unknown physical terminal '+component_id+':'+terminal_id)
            terminal=self._component_terminal(comp,terminal_id) if comp else (
                ducts[0].x+ducts[0].width/2, ducts[0].y+self.grid_size*2, duct_z)
            options=self._terminal_exit_options(comp,terminal,layout.components,enclosure_w,enclosure_h) if comp else [(terminal,terminal)]
            for _,anchor in options:
                path=self._nearest_network(self._to_grid(anchor),allowed,obstacles,max_x,max_y)
                if not path: continue
                points=[terminal,anchor]+[(self._undiscretize(x),self._undiscretize(y),terminal[2]) for x,y in path]
                points=self._remove_duplicate_points(points)
                # Retain the exact off-grid anchor; search starts at the nearest free grid cell.
                end=(points[-1][0],points[-1][1],duct_z)
                points=self._remove_duplicate_points(points+[end])
                lead_cache[key]=(points,path[-1],comp)
                return lead_cache[key]
            return None

        for net in nets:
            for conn in net.connections:
                try:
                    a=lead(conn.from_component,conn.from_terminal)
                    b=lead(conn.to_component,conn.to_terminal)
                except ValueError as exc:
                    raise RoutePlanningError(conn.id,net.id,str(exc)) from exc
                if not a or not b:
                    raise RoutePlanningError(conn.id,net.id,'No collision-free terminal lead reaches a wiring duct.')
                src, start, sc=a; dst, goal, tc=b
                # Distribute the bundle through trough depth so coincident trunks
                # occupy bounded lateral/depth slots. Fill is checked separately.
                level=plan['slots'][conn.id][1] if plan else duct_z+(len(routes)%8)*6
                lateral=plan['slots'][conn.id][0] if plan else ((len(routes)//8)%7-3)*3.2
                if not plan and len(routes)>=self.MAX_CONDUCTORS:
                    raise RoutePlanningError(conn.id,net.id,'Configured discrete bundle lanes exhausted; enlarge routing space.')
                src=self._remove_duplicate_points(src[:-1]+[(src[-1][0],src[-1][1],level),(src[-1][0]+lateral,src[-1][1],level),(src[-1][0]+lateral,src[-1][1]+lateral,level)])
                dst=self._remove_duplicate_points(dst[:-1]+[(dst[-1][0],dst[-1][1],level),(dst[-1][0]+lateral,dst[-1][1],level),(dst[-1][0]+lateral,dst[-1][1]+lateral,level)])
                key=(start,goal)
                if key not in trunk_cache:
                    path=self._manhattan_search(start,goal,blocked,max_x,max_y)
                    trunk_cache[key]=path
                path=trunk_cache[key]
                if not path:
                    raise RoutePlanningError(conn.id,net.id,'Physical wiring duct network is disconnected or blocked.')
                trunk=[(self._undiscretize(x)+lateral,self._undiscretize(y)+lateral,level) for x,y in path]
                points=self._remove_duplicate_points(src+trunk+list(reversed(dst)))
                # Locate actual trunk indices after duplicate removal, including same-cell trunks.
                try:points=self._orthogonalize(points,layout.components,sc,tc,enclosure_w,enclosure_h,enclosure_d)
                except ValueError as exc:raise RoutePlanningError(conn.id,net.id,str(exc)) from exc
                points=self._finalize(points)
                diameter=6.0 if net.id.startswith('NET-MAIN') else 3.0
                if conn.wire_class in {'PE','NEUTRAL'}: diameter=4.0
                diameter=plan['dimensions'][conn.id][0] if plan else conn.insulation_diameter_mm or diameter
                if plan is None:
                    from types import SimpleNamespace
                    from app.services.wire_geometry import build_wire_geometry
                    required=max(conn.minimum_bend_radius_mm or 0,diameter/2+.03)
                    # Final independent tube/enclosure/duct checks are also used
                    # while choosing a local transition, never suppressed later.
                    proxy=SimpleNamespace(components=layout.components,ducts=ducts,
                        enclosure_width=enclosure_w,enclosure_height=enclosure_h,enclosure_depth=enclosure_d,
                        validation_policy=SimpleNamespace(wire_clearance_mm=self.cfg.wire_clearance))
                    def geometry_fits(candidate):
                        inside_candidate=[i for i,p in enumerate(candidate) if trough_interior.covers(Point(*p[:2]))
                            and any(d.z+d.wall_mm<=p[2]<=d.z+d.depth-d.wall_mm for d in ducts)]
                        if not inside_candidate:return False
                        trial=WireRoute(id='ROUTE-'+conn.id,net_id=net.id,net_name=net.name,
                            from_component=conn.from_component,from_terminal=conn.from_terminal,
                            to_component=conn.to_component,to_terminal=conn.to_terminal,wire_class=conn.wire_class,
                            waypoints=[Waypoint3D(x=p[0],y=p[1],z=p[2]) for p in candidate],
                            length_mm=self._path_length(candidate),bend_count=self._count_bends(candidate),
                            wire_diameter_mm=diameter,minimum_bend_radius_mm=conn.minimum_bend_radius_mm,
                            duct_entry_index=inside_candidate[0],duct_exit_index=inside_candidate[-1])
                        try:build_wire_geometry(trial,proxy)
                        except ValueError:return False
                        return True
                    try:
                        points=self._fit_transition_bends(points,required,
                            lambda candidate:self._route_is_clear(candidate,layout.components,sc,tc,enclosure_w,enclosure_h,enclosure_d),
                            geometry_fits)
                    except ValueError as exc:raise RoutePlanningError(conn.id,net.id,str(exc)) from exc
                inside=[i for i,p in enumerate(points) if trough_interior.covers(Point(p[0],p[1])) and any(d.z+d.wall_mm<=p[2]<=d.z+d.depth-d.wall_mm for d in ducts)]
                if not inside:raise RoutePlanningError(conn.id,net.id,'No retained trunk lies in a wiring duct.')
                entry,exit=inside[0],inside[-1]
                if not self._route_is_clear(points,layout.components,sc,tc,enclosure_w,enclosure_h,enclosure_d):
                    raise RoutePlanningError(conn.id,net.id,'A terminal lead or duct trunk violates component clearance.')
                trunk_line=LineString([(p[0],p[1]) for p in trunk]) if len(trunk)>1 else None
                used=[d.id for d in ducts if (trunk_line.intersects(box(d.x,d.y,d.x+d.width,d.y+d.height)) if trunk_line else
                    d.x<=trunk[0][0]<=d.x+d.width and d.y<=trunk[0][1]<=d.y+d.height)]
                # Insulation outside diameter is an explicit generic estimate, not ampacity sizing.
                dimension_source='catalog' if plan else 'declared-unverified' if conn.insulation_diameter_mm else 'generic-preview-estimate'
                phase=re.search(r'L([123])',conn.from_terminal+' '+conn.to_terminal+' '+net.id)
                color=('#A6653E','#303844','#88939C')[int(phase.group(1))-1] if phase and conn.wire_class=='POWER' else self._wire_color(conn.wire_class)
                route=WireRoute(id='ROUTE-'+conn.id,net_id=net.id,net_name=net.name,
                    from_component=conn.from_component,from_terminal=conn.from_terminal,to_component=conn.to_component,to_terminal=conn.to_terminal,
                    wire_class=conn.wire_class,waypoints=[Waypoint3D(x=round(x,3),y=round(y,3),z=round(z,3)) for x,y,z in points],
                    length_mm=round(self._path_length(points),1),bend_count=self._count_bends(points),color_hex=color,
                    duct_ids=used,duct_entry_index=entry,duct_exit_index=exit,wire_diameter_mm=diameter,
                    conductor_id=conn.id,dimension_source=dimension_source,minimum_bend_radius_mm=conn.minimum_bend_radius_mm,
                    routing_algorithm='duct-Manhattan-A*/geometry-v2',status='PASS',
                    routing_config={'grid_mm':self.grid_size,'bend_penalty':2,'lane_lateral_mm':lateral,'lane_z_mm':level})
                if plan is None:
                    route.routing_config['transition_method']='bend-aware-coordinate-bands-v2'
                    route.routing_config['requested_lane_lateral_mm']=route.routing_config.pop('lane_lateral_mm')
                    route.routing_config['requested_lane_z_mm']=route.routing_config.pop('lane_z_mm')
                    route.routing_config['trunk_levels_mm']=sorted({p[2] for p in points[entry:exit+1]})
                if plan or any(c.mounting_constraint is not None or c.rotation_deg!=0 for c in layout.components):
                    # Quantize search points, never a reviewed/local terminal
                    # anchor: its exact transform is shared with PDM and CAD.
                    route.waypoints[0]=Waypoint3D(x=points[0][0],y=points[0][1],z=points[0][2])
                    route.waypoints[-1]=Waypoint3D(x=points[-1][0],y=points[-1][1],z=points[-1][2])
                if plan:
                    route.routing_algorithm='duct-Manhattan-A*/data-v1'
                    route.routing_config['conductor_component_version_id']=conn.conductor_catalog.component_version_id
                    route.routing_config['capacity_method']='reviewed-whole-network-shelves-v1'
                if any(d.allowed_wire_classes and conn.wire_class not in d.allowed_wire_classes for d in ducts if d.id in used):
                    raise RoutePlanningError(conn.id,net.id,'The route uses a duct that forbids its electrical routing class.')
                routes.append(route)
        for d in ducts:
            d.route_ids=[r.id for r in routes if d.id in r.duct_ids]
            if plan:
                from app.algorithms.routing_constraints import check_duct_capacity
                used,fill,area=check_duct_capacity(d,routes)
                d.wire_area_mm2=round(used,6);d.capacity_pct=round(fill,6);d.usable_area_mm2=area
                d.max_fill_pct=d.capacity_contract.section.value.maximum_fill_pct
                continue
            d.wire_area_mm2=round(sum(math.pi*(r.wire_diameter_mm/2)**2 for r in routes if d.id in r.duct_ids),2)
            d.capacity_pct=round(100*d.wire_area_mm2/max(1,d.usable_area_mm2),2)
            if d.capacity_pct>d.max_fill_pct:
                raise RoutePlanningError(d.route_ids[-1] if d.route_ids else '', '', 'Wiring duct '+d.id+' exceeds its configured fill capacity.')
        return routes

    def _nearest_network(self,start,allowed,blocked,max_x,max_y):
        """Dijkstra to the nearest reachable trough; deterministic, no corner cutting."""
        if start in blocked or not self._valid_cell(start,max_x,max_y): return []
        queue=[(0.0,start)]; scores={start:0.0}; parent={start:None}
        while queue:
            distance,p=heapq.heappop(queue)
            if distance>scores[p]: continue
            if p in allowed: return self._reconstruct_path(parent,p)
            for dx,dy in ((1,0),(-1,0),(0,1),(0,-1)):
                q=(p[0]+dx,p[1]+dy)
                if q in blocked or not self._valid_cell(q,max_x,max_y): continue
                if dx and dy and ((p[0]+dx,p[1]) in blocked or (p[0],p[1]+dy) in blocked): continue
                score=distance+(math.sqrt(2) if dx and dy else 1)
                if score<scores.get(q,float('inf')):
                    scores[q]=score;parent[q]=p;heapq.heappush(queue,(score,q))
        return []

    def _manhattan_search(self,start,goal,blocked,max_x,max_y):
        # Ducts require orthogonal paths. Theta* shortcuts would leave this
        # manufacturing constraint; retain the original JPS/Theta router for open space.
        first=(*start,-1);queue=[(0,0,first)];scores={first:0};parents={first:None}
        while queue:
            _,cost,state=heapq.heappop(queue)
            if cost!=scores[state]:continue
            x,y,d=state
            if (x,y)==goal:
                path=[]
                while state is not None:
                    path.append(state[:2]);state=parents[state]
                return list(reversed(path))
            for dx,dy,axis in ((1,0,0),(-1,0,0),(0,1,1),(0,-1,1)):
                q=(x+dx,y+dy)
                if q in blocked or not self._valid_cell(q,max_x,max_y):continue
                value=cost+1+(2 if d!=-1 and d!=axis else 0);n=(*q,axis)
                if value<scores.get(n,float('inf')):
                    scores[n]=value;parents[n]=state
                    heapq.heappush(queue,(value+abs(q[0]-goal[0])+abs(q[1]-goal[1]),value,n))
        return []

    @staticmethod
    def _finalize(points):
        # A lead can meet a trunk beyond the nearest grid turn. Remove a
        # collinear out-and-back detour before bend construction; the shortened
        # segment is a subset of the already obstacle-checked segments.
        result=[]
        for p in points:
            while len(result)>1:
                a,b=result[-2:];u=[b[k]-a[k] for k in range(3)];v=[p[k]-b[k] for k in range(3)]
                cross=(u[1]*v[2]-u[2]*v[1],u[2]*v[0]-u[0]*v[2],u[0]*v[1]-u[1]*v[0])
                if sum(x*x for x in cross)>1e-10:break
                result.pop()
            if not result or math.dist(result[-1],p)>1e-7:result.append(p)
        return result

    def _orthogonalize(self,points,components,src,dst,width,height,depth):
        from itertools import permutations
        index=0
        while index<len(points)-1:
            a,b=points[index:index+2]
            axes=[k for k in range(3) if abs(a[k]-b[k])>1e-7]
            if len(axes)<=1:
                index+=1;continue
            for order in permutations(axes):
                cursor=list(a);bridge=[]
                for axis in order:
                    cursor[axis]=b[axis];bridge.append(tuple(cursor))
                candidate=points[:index+1]+bridge+points[index+2:]
                if self._route_is_clear(candidate,components,src,dst,width,height,depth):
                    points=candidate;index+=len(bridge);break
            else:raise ValueError('No obstacle-clear orthogonal terminal approach fits the routing grid.')
        return points

    def _fit_transition_bends(self,points,radius,clear,geometry_fits):
        """Bounded local repair of coordinate bands; terminal anchors stay exact.

        Shift a floating coordinate shared by contiguous orthogonal segments.
        This lengthens short depth/lateral transitions without adding a free-air
        trunk or changing the Manhattan graph. Every candidate retains obstacle
        checks; only a fully validated swept/duct envelope can be returned.
        """
        minimum=(math.ceil(radius/.45*1000)+1)/1000
        def short(path):
            if len(path)<3:return []
            return [(i,next(k for k in range(3) if abs(a[k]-b[k])>1e-7),math.dist(a,b))
                for i,(a,b) in enumerate(zip(path,path[1:])) if math.dist(a,b)<minimum-1e-7]
        def score(path):
            failures=short(path)
            return (len(failures),sum(minimum-d for _,_,d in failures),self._path_length(path))
        initial=tuple(tuple(p) for p in points)
        queue=[(score(initial),0,initial)];seen={initial};counter=0
        for _ in range(256):
            if not queue:break
            _,_,path=heapq.heappop(queue)
            failures=short(path)
            if not failures and geometry_fits(path):return list(path)
            for index,axis,distance in failures:
                direction=1 if path[index+1][axis]>path[index][axis] else -1
                for vertex,sign in ((index,-direction),(index+1,direction)):
                    lo=hi=vertex
                    while lo>0 and abs(path[lo-1][axis]-path[vertex][axis])<1e-7:lo-=1
                    while hi<len(path)-1 and abs(path[hi+1][axis]-path[vertex][axis])<1e-7:hi+=1
                    if lo==0 or hi==len(path)-1:continue
                    for movement in (minimum-distance,minimum-distance+self.grid_size,minimum-distance+2*self.grid_size):
                        candidate=[list(p) for p in path]
                        for j in range(lo,hi+1):candidate[j][axis]=round(candidate[j][axis]+sign*movement,3)
                        candidate=tuple(tuple(p) for p in self._finalize(candidate))
                        if candidate in seen:continue
                        seen.add(candidate)
                        if len(candidate)<2 or not clear(candidate):continue
                        counter+=1;heapq.heappush(queue,(score(candidate),counter,candidate))
        raise ValueError('No obstacle-clear bend-feasible terminal/lane transition fits the wiring ducts.')
