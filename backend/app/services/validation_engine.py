from typing import List, Tuple
from shapely.geometry import LineString, box, Point
from shapely.ops import unary_union
from app.algorithms.layout_config import LayoutConfig
from app.models.cem import CanonicalEngineeringModel
from app.models.pdm import PhysicalComponent, PhysicalDesignModel, ValidationViolation
from app.geometry.transforms import (component_bounds, component_footprint, local_to_enclosure,
                                     bounds_of, transformed_box, terminal_anchor, TOLERANCE_MM)


class ValidationEngine:
    """Checks prototype physical constraints, including density, not thermal safety.

    M08 thermal capability is assessed separately by engineering.thermal_screen.
    These strict W/L constraints establish no temperature-rise or compliance result.
    """

    def validate_pdm(self, pdm: PhysicalDesignModel, cem: CanonicalEngineeringModel = None,
                     layout_config: LayoutConfig = None) -> List[ValidationViolation]:
        violations = []
        layout_config = layout_config or LayoutConfig()
        policy = pdm.validation_policy

        components = pdm.components
        enc_w = pdm.enclosure_width
        enc_h = pdm.enclosure_height
        if cem is not None:
            from app.geometry.permissions import validate_rotations
            try:validate_rotations(pdm,cem)
            except ValueError as exc:
                violations.append(ValidationViolation(type='ORIENTATION',severity='CRITICAL',object_a=pdm.id,
                    required_value=0,actual_value=0,unit='deg',message=str(exc)))

        # 1. Component Overlap & Clearance Checks
        boxes = []
        for c in components:
            try:
                poly = component_footprint(c)
            except ValueError as exc:
                violations.append(ValidationViolation(type='ORIENTATION', severity='CRITICAL', object_a=c.id,
                    required_value=0, actual_value=0, unit='deg', message=str(exc)))
                continue
            boxes.append((c, poly))

        # Unsupported geometry cannot enter downstream route/CAD checks.
        if len(boxes) != len(components):
            return violations
        footprints = {id(c): polygon for c, polygon in boxes}

        for i in range(len(boxes)):
            c1, poly1 = boxes[i]

            # Boundary containment check
            plate_x0, plate_y0 = pdm.mounting_plate_x, pdm.mounting_plate_y
            plate_x1 = plate_x0 + (pdm.mounting_plate_width or enc_w - 2 * plate_x0)
            plate_y1 = plate_y0 + (pdm.mounting_plate_height or enc_h - 2 * plate_y0)
            x0, y0, x1, y1 = poly1.bounds
            if (x0 < max(0, plate_x0) - TOLERANCE_MM or x1 > min(enc_w, plate_x1) + TOLERANCE_MM
                    or y0 < max(0, plate_y0) - TOLERANCE_MM or y1 > min(enc_h, plate_y1) + TOLERANCE_MM):
                violations.append(ValidationViolation(
                    type="BOUNDARY",
                    severity="CRITICAL",
                    object_a=c1.id,
                    required_value=0,
                    actual_value=-1,
                    unit="mm",
                    message=f"Component {c1.name} ({c1.id}) exceeds panel enclosure boundary."
                ))

            for j in range(i + 1, len(boxes)):
                c2, poly2 = boxes[j]

                # Overlap check
                if poly1.intersects(poly2):
                    inter_area = poly1.intersection(poly2).area
                    if inter_area > 0.01:
                        violations.append(ValidationViolation(
                            type="OVERLAP",
                            severity="CRITICAL",
                            object_a=c1.id,
                            object_b=c2.id,
                            required_value=0.0,
                            actual_value=round(inter_area, 1),
                            unit="mm²",
                            message=f"Collision detected between {c1.name} and {c2.name}."
                        ))

                # Clearance distance check
                dist = poly1.distance(poly2)
                min_req = policy.din_clearance_mm if c1.rail_id and c1.rail_id==c2.rail_id else (
                    0 if c1.rail_id and c2.rail_id else policy.plate_clearance_mm)
                if dist < min_req - 1e-6 and poly1.intersection(poly2).area <= .01:
                    violations.append(ValidationViolation(
                        type="CLEARANCE",
                        severity="CRITICAL",
                        object_a=c1.id,
                        object_b=c2.id,
                        required_value=min_req,
                        actual_value=round(dist, 1),
                        unit="mm",
                        message=f"Clearance between {c1.id} and {c2.id} ({round(dist, 1)}mm) is less than required {min_req}mm."
                    ))

        # 2. Thermal Density Index Check
        thermal_index = pdm.total_heat_loss_watts / max(1.0, (enc_w * enc_h * pdm.enclosure_depth) / 1000000.0)
        pdm.thermal_density_index = round(thermal_index, 6)

        thermal_limit = policy.thermal_density_limit_w_per_l
        if thermal_index > thermal_limit + 1e-9:
            violations.append(ValidationViolation(
                type="THERMAL",
                severity="CRITICAL",
                object_a="ENCLOSURE",
                required_value=thermal_limit,
                actual_value=round(thermal_index, 6),
                unit="W/L",
                message=f"Thermal load density {thermal_index:.6f} W/L exceeds {thermal_limit:g} W/L; select an enclosure of at least {pdm.total_heat_loss_watts/thermal_limit:.1f} litres."
            ))

        component_ids = {component.cem_component_id for component in pdm.components}
        component_by_cem_id = {component.cem_component_id: component for component in pdm.components}
        if len({route.id for route in pdm.routes}) != len(pdm.routes):
            violations.append(ValidationViolation(type="IDENTITY", severity="CRITICAL", object_a="ROUTES",
                required_value=0, actual_value=len(pdm.routes) - len({route.id for route in pdm.routes}), unit="duplicates",
                message="Route IDs must be unique."))
        for route in pdm.routes:
            for endpoint in (route.from_component, route.to_component):
                if endpoint != "PANEL_ROOT" and endpoint not in component_ids:
                    violations.append(ValidationViolation(type="IDENTITY", severity="CRITICAL", object_a=route.id,
                        object_b=endpoint, required_value=1, actual_value=0, unit="references",
                        message=f"Route {route.id} references a component absent from the PDM."))
            for point in route.waypoints:
                if not (0 <= point.x <= enc_w and 0 <= point.y <= enc_h and 0 <= point.z <= pdm.enclosure_depth):
                    violations.append(ValidationViolation(type="BOUNDARY", severity="CRITICAL", object_a=route.id,
                        required_value=0, actual_value=-1, unit="mm", message=f"Route {route.id} leaves the enclosure bounds."))

            endpoint_components = []
            for side, component_id, terminal_id, waypoint in (
                ("from", route.from_component, route.from_terminal, route.waypoints[0] if route.waypoints else None),
                ("to", route.to_component, route.to_terminal, route.waypoints[-1] if route.waypoints else None),
            ):
                component = component_by_cem_id.get(component_id)
                endpoint_components.append(component)
                if component_id == "PANEL_ROOT":
                    continue
                terminal = next((t for t in component.terminals if t.get("id") == terminal_id), None) if component else None
                if terminal is None or waypoint is None:
                    violations.append(ValidationViolation(type="TERMINAL", severity="CRITICAL", object_a=route.id,
                        object_b=component_id, required_value=1, actual_value=0, unit="references",
                        message=f"Route {route.id} has no valid {side} terminal reference."))
                    continue
                try:expected=terminal_anchor(component,terminal_id)
                except ValueError:
                    violations.append(ValidationViolation(type='TERMINAL',severity='CRITICAL',object_a=route.id,
                        required_value=1,actual_value=0,unit='coordinates',message='Terminal coordinates are missing or invalid.'))
                    continue
                actual = (waypoint.x, waypoint.y, waypoint.z)
                deviation = max(abs(expected[i] - actual[i]) for i in range(3))
                tolerance=TOLERANCE_MM if component.mounting_constraint is not None or component.rotation_deg!=0 or route.routing_algorithm=='duct-Manhattan-A*/data-v1' else .11
                if deviation > tolerance:
                    violations.append(ValidationViolation(type="TERMINAL", severity="CRITICAL", object_a=route.id,
                        object_b=component_id, required_value=tolerance, actual_value=deviation, unit="mm",
                        message=f"Route {route.id} does not begin or end at its declared {side} terminal."))

            if len(route.waypoints) >= 2:
                clearance = policy.wire_clearance_mm
                last_segment = len(route.waypoints) - 2
                for index, (a, b) in enumerate(zip(route.waypoints, route.waypoints[1:])):
                    buffered_segment = LineString([(a.x, a.y), (b.x, b.y)]).buffer(clearance, cap_style="square")
                    for component in components:
                        if index == 0 and component is endpoint_components[0]:
                            continue
                        if index == last_segment and component is endpoint_components[1]:
                            continue
                        footprint = footprints[id(component)]
                        if buffered_segment.intersects(footprint):
                            violations.append(ValidationViolation(type="ROUTE_CLEARANCE", severity="CRITICAL",
                                object_a=route.id, object_b=component.id, required_value=clearance,
                                actual_value=0, unit="mm", message=f"Route {route.id} violates wire clearance at {component.id}."))
                            break

        if cem is not None:
            electrical={c.id:c for c in cem.components}
            zones={z.name:z for z in pdm.zones}
            for component in pdm.components:
                source=electrical.get(component.cem_component_id)
                if source is None or source.engineering_contract is None or component.mounting_constraint is None:continue
                zone=zones.get(component.zone_name);lo,hi=component_bounds(component)
                if zone is None or any(lo[k]<getattr(zone,axis+'_min')-TOLERANCE_MM or hi[k]>getattr(zone,axis+'_max')+TOLERANCE_MM for k,axis in enumerate(('x','y','z'))):
                    violations.append(ValidationViolation(type='ZONE',severity='CRITICAL',object_a=component.id,
                        required_value=1,actual_value=0,unit='functional zone',message='Reviewed device envelope leaves its assigned functional zone or the zone is missing.'))
            strict=pdm.construction.get('routing_policy')=='reviewed-v1' or any(c.conductor_catalog is not None for c in cem.connections) or any(d.capacity_contract is not None for d in pdm.ducts)
            if strict and (cem.connections or pdm.routes):
                from types import SimpleNamespace
                from app.algorithms.routing_constraints import reviewed_plan,check_duct_capacity
                try:
                    plan=reviewed_plan(SimpleNamespace(components=pdm.components),cem.nets,pdm.ducts,cem)
                    for duct in pdm.ducts:check_duct_capacity(duct,pdm.routes)
                    for route in pdm.routes:
                        dimension=plan['dimensions'].get(route.conductor_id)
                        if dimension is None or (route.wire_diameter_mm,route.minimum_bend_radius_mm)!=dimension:
                            raise ValueError('Routed conductor dimensions differ from exact-version evidence.')
                        connection=next((c for c in cem.connections if c.id==route.conductor_id),None)
                        if (connection is None or connection.conductor_catalog is None
                                or route.routing_algorithm!='duct-Manhattan-A*/data-v1'
                                or route.routing_config.get('conductor_component_version_id')!=connection.conductor_catalog.component_version_id):
                            raise ValueError('Reviewed route lacks its active routing method and exact conductor version reference.')
                except ValueError as exc:
                    violations.append(ValidationViolation(type='ROUTING_DATA',severity='CRITICAL',object_a=pdm.id,
                        required_value=1,actual_value=0,unit='reviewed evidence',message=str(exc)))
            cem_ids = {component.id for component in cem.components}
            pdm_ids = {component.cem_component_id for component in pdm.components}
            for missing in sorted(cem_ids - pdm_ids):
                violations.append(ValidationViolation(type="IDENTITY", severity="CRITICAL", object_a=missing,
                    required_value=1, actual_value=0, unit="components", message=f"CEM component {missing} has no PDM placement."))
            for extra in sorted(pdm_ids - cem_ids):
                violations.append(ValidationViolation(type="IDENTITY", severity="CRITICAL", object_a=extra,
                    required_value=0, actual_value=1, unit="components", message=f"PDM component {extra} has no CEM component."))
            route_by_connection = {route.id.removeprefix("ROUTE-"): route for route in pdm.routes}
            for net in cem.nets:
                for conn in net.connections:
                    route = route_by_connection.get(conn.id)
                    if route is None:
                        violations.append(ValidationViolation(type="IDENTITY", severity="CRITICAL", object_a=conn.id,
                            required_value=1, actual_value=0, unit="routes", message=f"CEM connection {conn.id} has no PDM route."))
                    elif (route.net_id != net.id or route.from_component != conn.from_component
                          or route.from_terminal != conn.from_terminal or route.to_component != conn.to_component
                          or route.to_terminal != conn.to_terminal):
                        violations.append(ValidationViolation(type="IDENTITY", severity="CRITICAL", object_a=route.id,
                            object_b=conn.id, required_value=1, actual_value=0, unit="references",
                            message=f"PDM route {route.id} does not match CEM connection {conn.id}."))

        if pdm.ducts:
            def problem(kind, object_id, message, actual=0, required=1, severity='CRITICAL'):
                violations.append(ValidationViolation(type=kind,severity=severity,object_a=object_id,
                    required_value=required,actual_value=actual,unit='mm' if kind!='DUCT_CAPACITY' else '%',message=message))
            network=unary_union([box(d.x,d.y,d.x+d.width,d.y+d.height) for d in pdm.ducts])
            duct_ids={d.id for d in pdm.ducts}
            for d in pdm.ducts:
                if (d.x<pdm.mounting_plate_x or d.y<pdm.mounting_plate_y or
                    d.x+d.width>pdm.mounting_plate_x+(pdm.mounting_plate_width or enc_w) or
                    d.y+d.height>pdm.mounting_plate_y+(pdm.mounting_plate_height or enc_h) or
                    d.z<pdm.mounting_plate_z or d.z+d.depth>pdm.enclosure_depth):
                    problem('DUCT_BOUNDARY',d.id,'Wiring duct leaves the backplate or enclosure.')
                footprint=box(d.x,d.y,d.x+d.width,d.y+d.height)
                for c in components:
                    if footprint.intersection(footprints[id(c)]).area>.01:
                        problem('DUCT_COLLISION',d.id,f'Wiring duct overlaps component {c.id}.')
                import math
                used_area=sum(math.pi*(r.wire_diameter_mm/2)**2 for r in pdm.routes if d.id in r.duct_ids)
                section=(min(d.width,d.height)-2*d.wall_mm)*(d.depth-d.wall_mm)
                actual_fill=100*used_area/max(1,section)
                if actual_fill>d.max_fill_pct:
                    problem('DUCT_CAPACITY',d.id,'Estimated insulated-wire area exceeds the configured duct fill limit.',round(actual_fill,2),d.max_fill_pct)
            for route in pdm.routes:
                start,end=route.duct_entry_index,route.duct_exit_index
                if (start is None or end is None or not 0<=start<=end<len(route.waypoints) or
                    not route.duct_ids or not set(route.duct_ids).issubset(duct_ids)):
                    problem('DUCT_ROUTING',route.id,'Route has no valid duct-trunk references or indices.');continue
                points=route.waypoints[start:end+1]
                path=LineString([(p.x,p.y) for p in points]) if len(points)>1 else Point(points[0].x,points[0].y)
                if isinstance(path,LineString) and path.length<1e-9:
                    path=Point(points[0].x,points[0].y)
                envelope=path.buffer(route.wire_diameter_mm/2) if isinstance(path,Point) else path.buffer(route.wire_diameter_mm/2,cap_style='flat',join_style='mitre')
                if not network.buffer(.01).covers(envelope):
                    problem('DUCT_ROUTING',route.id,'A trunk segment leaves the physical wiring-duct network.')
                if any(not any(d.id in route.duct_ids and d.x-.01<=p.x<=d.x+d.width+.01 and d.y-.01<=p.y<=d.y+d.height+.01
                    and d.z+d.wall_mm-.01<=p.z<=d.z+d.depth-d.wall_mm+.01 for d in pdm.ducts) for p in points):
                    problem('DUCT_ROUTING',route.id,'A trunk point is outside its declared duct volume.')
        # The cabinet cavity must contain the full device envelope, including depth.
        for c in components:
            if c.position.z < pdm.mounting_plate_z or c.position.z+c.depth > pdm.enclosure_depth-5:
                violations.append(ValidationViolation(type='BOUNDARY',severity='CRITICAL',object_a=c.id,
                    required_value=pdm.enclosure_depth-5,actual_value=c.position.z+c.depth,unit='mm',
                    message='Component depth leaves the cabinet cavity or intersects the backplate.'))
        violations.extend(self.validate_mounting_and_access(pdm))
        return violations

    def validate_mounting_and_access(self, pdm):
        """Independent datum and service-volume checks for declared data.

        No inferred mounting/access PASS is assigned to historical components
        without these records. Reviewed physical paths must supply both.
        """
        failures = []
        rails = {r.id: r for r in pdm.rails}

        def fail(kind, c, message, other=None):
            failures.append(ValidationViolation(type=kind, severity='CRITICAL', object_a=c.id,
                object_b=other, required_value=0, actual_value=1, unit='mm', message=message))

        for c in pdm.components:
            constraint = c.mounting_constraint
            if constraint:
                point = local_to_enclosure(c, tuple(getattr(constraint.local_anchor, k) for k in ('x', 'y', 'z')))
                if constraint.interface == 'DIN':
                    rail = rails.get(c.rail_id)
                    if rail is None or rail.orientation != 'HORIZONTAL' or rail.profile_height!=35 or rail.profile_depth!=7.5:
                        fail('MOUNTING', c, 'A supported horizontal 35/7.5 mm DIN rail is required.', c.rail_id)
                    elif (not rail.x-TOLERANCE_MM <= point[0] <= rail.x+rail.length+TOLERANCE_MM
                          or abs(point[1]-rail.y-constraint.support_offset_y_mm) > TOLERANCE_MM
                          or abs(point[2]-rail.z-rail.profile_depth-constraint.support_offset_z_mm) > TOLERANCE_MM):
                        fail('MOUNTING', c, 'Device mounting datum does not lie on its declared DIN support.', rail.id)
                elif c.rail_id or abs(point[2]-pdm.mounting_plate_z-constraint.support_offset_z_mm) > TOLERANCE_MM:
                    fail('MOUNTING', c, 'Device mounting datum does not lie on the mounting plate.')
            for envelope in c.access_envelopes or []:
                lower = tuple(getattr(envelope.local_min, k) for k in ('x', 'y', 'z'))
                upper = tuple(getattr(envelope.local_max, k) for k in ('x', 'y', 'z'))
                if any(a >= b for a, b in zip(lower, upper)):
                    fail('ACCESSIBILITY', c, 'Access envelope must have positive extents.'); continue
                lo, hi = bounds_of(transformed_box(c, lower, upper))
                if any(lo[k] < -TOLERANCE_MM or hi[k] > bound+TOLERANCE_MM
                       for k, bound in enumerate((pdm.enclosure_width, pdm.enclosure_height, pdm.enclosure_depth))):
                    fail('ACCESSIBILITY', c, 'Service access leaves the enclosure cavity.')
                obstacles = [(other.id, *component_bounds(other)) for other in pdm.components if other.id != c.id]
                obstacles += [(d.id, (d.x, d.y, d.z), (d.x+d.width, d.y+d.height, d.z+d.depth)) for d in pdm.ducts]
                obstacles += [(r.id,(r.x,r.y,r.z),(r.x+r.length,r.y+r.profile_height,r.z+r.profile_depth))
                              for r in pdm.rails if r.id!=c.rail_id]
                for identity, a, b in obstacles:
                    if all(min(hi[k], b[k])-max(lo[k], a[k]) > TOLERANCE_MM for k in range(3)):
                        fail('ACCESSIBILITY', c, 'Service access intersects a device or cable duct.', identity)
        return failures
