"""Data-backed routing preflight and conservative whole-network bundle slots.

Unknown source/dimension/clamp data fails explicitly. This is geometric software
screening, not conductor ampacity or a standards/manufacturing qualification.
"""
import math
from collections import defaultdict


def reviewed_plan(layout,nets,ducts,cem):
    def unresolved(message):raise ValueError('UNRESOLVED: '+message)
    connections=[c for n in nets for c in n.connections]
    if len({c.id for c in connections})!=len(connections):raise ValueError('Routing connection IDs must be unique.')
    if cem is None:unresolved('Pinned component terminal evidence is required.')
    components={c.id:c for c in cem.components}
    from app.geometry.permissions import permitted_rotations
    if any(c.cem_component_id not in components or c.rotation_deg not in permitted_rotations(components[c.cem_component_id],c) for c in layout.components):
        unresolved('Reviewed component mounting and exact local terminal anchors are required.')
    values={};terminals=defaultdict(list)
    for c in connections:
        catalog=c.conductor_catalog
        data=catalog.engineering.conductor if catalog else None
        fields=('material','construction','insulation','cross_section','outside_diameter','minimum_bend_radius','bend_conditions')
        if data is None or any(getattr(data,k).state!='REVIEWED' for k in fields):
            unresolved('Every connection requires reviewed conductor dimensions, bend conditions and an exact conductor version.')
        if (c.insulation_diameter_mm!=data.outside_diameter.value.value or c.minimum_bend_radius_mm!=data.minimum_bend_radius.value.value
                or c.cross_section_mm2!=data.cross_section.value.value or c.conductor_material!=data.material.value
                or c.conductor_class!=data.construction.value or c.insulation_type!=data.insulation.value
                or not c.termination or c.design_current_a is None):
            unresolved('Connection properties differ from pinned conductor/clamp evidence.')
        values[c.id]=(data.outside_diameter.value.value,data.minimum_bend_radius.value.value)
        for component,terminal in ((c.from_component,c.from_terminal),(c.to_component,c.to_terminal)):
            if component not in components:unresolved('Physical enclosure terminal/clamp evidence is missing; no virtual terminal fallback is permitted.')
            terminals[component,terminal].append(c)
    for (component,terminal),wires in terminals.items():
        contract=components[component].engineering_contract
        record=next((t for t in contract.terminals or [] if t.id==terminal),None) if contract else None
        if record is None or record.capacities.state!='REVIEWED':unresolved('Reviewed terminal conductor-count, section and current capacity is missing.')
        if not any(cap.conductor_count==len(wires) and sum(w.design_current_a for w in wires)<=cap.current.value+1e-9
            and all(w.conductor_material==cap.conductor_material and w.conductor_class==cap.conductor_class
                and w.termination==cap.termination and cap.minimum_cross_section.value<=w.cross_section_mm2<=cap.maximum_cross_section.value for w in wires)
            for cap in record.capacities.value):
            raise ValueError('Terminal capacity is infeasible at '+component+':'+terminal+'.')
    sections=[]
    for duct in ducts:
        capacity=duct.capacity_contract
        if capacity is None or capacity.component_version_id!=duct.component_version_id or capacity.section.state!='REVIEWED':
            unresolved('Every used duct requires exact-version reviewed capacity and segregation data.')
        section=capacity.section.value
        if duct.orientation not in ('HORIZONTAL','VERTICAL'):
            raise ValueError('Unsupported wiring duct orientation.')
        if section.wall_mm is not None and abs(duct.wall_mm-section.wall_mm)>1e-9:
            raise ValueError('Duct wall thickness differs from its reviewed contract.')
        if (section.internal_width_mm>min(duct.width,duct.height)-2*duct.wall_mm+1e-9
                or section.internal_depth_mm>duct.depth-2*duct.wall_mm+1e-9):
            raise ValueError('Duct capacity exceeds its physical interior.')
        classes={c.wire_class for c in connections}
        if not any(classes.issubset(group) for group in section.permitted_class_groups):
            raise ValueError('Duct segregation does not permit this connected-network wire-class bundle.')
        sections.append(section)
    if not sections:unresolved('Reviewed duct section data is missing.')
    # The tube validator includes a 0.03 mm arc-sampling allowance; preserve
    # another 0.001 mm for routing waypoint quantization rather than relaxing it.
    surface_allowance=.031
    width=min(s.internal_width_mm for s in sections)-2*surface_allowance
    depth=min(s.internal_depth_mm for s in sections)-2*surface_allowance
    spacing=max(s.minimum_wire_separation_mm for s in sections)
    bottom=max(d.z+d.wall_mm for d in ducts)+surface_allowance
    top=min(d.z+d.depth-d.wall_mm for d in ducts)-surface_allowance
    depth=min(depth,top-bottom)
    # Shelf packing uses actual outside diameters, with a symmetric lateral
    # offset per shelf. Full-network scope is conservative across every duct.
    rows=[];row=[];used=0;height=0;z=0
    for c in connections:
        diameter=values[c.id][0]
        if row and used+spacing+diameter>width+1e-9:
            rows.append((row,used,height,z));z+=height+spacing;row=[];used=0;height=0
        if diameter>width+1e-9 or z+max(height,diameter)>depth+1e-9:
            raise ValueError('Insulated conductors cannot fit the available duct section.')
        x=used+(spacing if row else 0);row.append((c.id,x,diameter));used=x+diameter;height=max(height,diameter)
    if row:rows.append((row,used,height,z))
    slots={}
    for row,used,height,z in rows:
        for identity,x,diameter in row:slots[identity]=(x+diameter/2-used/2,bottom+z+height/2)
    # The declared radius is a lower bound. A swept tube also needs a positive
    # inner bend radius after its sampling envelope is included.
    margin=max((abs(slots[c.id][0])+values[c.id][0]/2+max(values[c.id][1],values[c.id][0]/2+.03)
                for c in connections),default=0)+max(d.wall_mm for d in ducts)+surface_allowance
    return dict(dimensions=values,slots=slots,margin=margin,
        maximum_diameter=max((v[0] for v in values.values()),default=0))


def check_duct_capacity(duct,routes):
    """Use unrounded areas at the exact fill limit; rounding is presentation."""
    contract=duct.capacity_contract
    if contract is None or contract.component_version_id!=duct.component_version_id or contract.section.state!='REVIEWED':
        raise ValueError('UNRESOLVED: Reviewed duct capacity evidence is missing or differs from its version.')
    section=contract.section.value
    used=sum(math.pi*(r.wire_diameter_mm/2)**2 for r in routes if duct.id in r.duct_ids)
    area=section.internal_width_mm*section.internal_depth_mm
    fill=100*used/area
    if fill>section.maximum_fill_pct+1e-9:raise ValueError('Reviewed duct fill capacity is infeasible at '+duct.id+'.')
    classes={r.wire_class for r in routes if duct.id in r.duct_ids}
    if not any(classes.issubset(group) for group in section.permitted_class_groups):raise ValueError('Reviewed duct segregation is infeasible at '+duct.id+'.')
    return used,fill,area
