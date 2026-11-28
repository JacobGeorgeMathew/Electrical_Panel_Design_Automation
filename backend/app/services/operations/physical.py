"""Authoritative, bounded physical draft edits over server-owned snapshots.

Coordinates are absolute enclosure millimetres, including mounting offsets.
Check known placement constraints without evaluating obsolete routes. Successful
edits still need explicit Recompute: the registry invalidates routing, physical
validation and CAD. No optimization, routing or publication occurs here.
"""
from math import isfinite

from app.models.pdm import Position3D, ValidationViolation
from app.services.design_errors import DesignError
from app.services.validation_engine import ValidationEngine
from app.geometry.transforms import component_bounds, orthogonal_rotation
from app.geometry.permissions import validate_rotations, permitted_rotations


def reject(op, code, message, **details):
    raise DesignError(code, message, {'operation_id': str(op.operation_id), **details})


def physical_target(candidate, op):
    pdm = candidate.snapshots.pdm
    component = next((c for c in pdm.components if c.id == op.target.pdm_component_id), None)
    if component is None or component.cem_component_id != op.target.cem_component_id:
        reject(op, 'OPERATION_TARGET', 'Physical and electrical target IDs must match an existing component.')
    try:
        validate_rotations(pdm,candidate.snapshots.cem)
    except ValueError as exc:
        reject(op, 'UNSUPPORTED_ROTATION', str(exc))
    return component


def validate_placement(pdm, op, cem=None):
    dimensions = [pdm.enclosure_width, pdm.enclosure_height, pdm.enclosure_depth]
    dimensions += [value for c in pdm.components for value in (c.width, c.height, c.depth)]
    dimensions += [value for value in (pdm.mounting_plate_width, pdm.mounting_plate_height)
                   if value is not None]
    dimensions += [value for d in pdm.ducts for value in (d.width,d.height,d.depth)]
    dimensions += [value for r in pdm.rails for value in (r.length,r.profile_height,r.profile_depth)]
    if any(value <= 0 or not isfinite(value) for value in dimensions):
        reject(op, 'OPERATION_GEOMETRY', 'Positive finite server-owned physical dimensions are required.')
    if any(not isfinite(d.wall_mm) or d.wall_mm<0 or min(d.width,d.height)<=2*d.wall_mm or d.depth<=2*d.wall_mm for d in pdm.ducts):
        reject(op,'OPERATION_GEOMETRY','Duct walls must leave a positive interior section.')
    # The existing validator checks backplate XY offsets/extents, cabinet depth,
    # overlap, saved-policy clearances, thermal density and duct/device collision.
    # Use a copy: validate_pdm updates thermal metadata. Routes are stale after a
    # move, so route/terminal/fill checks remain unresolved until Recompute.
    placement = pdm.model_copy(deep=True)
    placement.routes = []
    electrical=cem.model_copy(update={'connections':[],'nets':[]}) if cem is not None else None
    violations = ValidationEngine().validate_pdm(placement,electrical)
    # A prior enclosure edit can leave stale plate extents. Containment in that
    # plate must never grant permission to leave the actual cabinet in XY.
    for component in placement.components:
        lower,upper=component_bounds(component)
        if (lower[0] < 0 or lower[1] < 0
                or upper[0] > placement.enclosure_width or upper[1] > placement.enclosure_height):
            violations.append(ValidationViolation(type='BOUNDARY', severity='CRITICAL',
                object_a=component.id, required_value=0, actual_value=-1, unit='mm',
                message='Component envelope leaves the enclosure.'))
    if violations:
        reject(op, 'OPERATION_PHYSICAL_CONSTRAINT', 'Physical edit violates known placement constraints.',
               violations=[v.model_dump(mode='json') for v in violations])


def move_component(candidate, op, choices=None):
    component = physical_target(candidate, op)
    before = component.position.model_dump()
    after = op.parameters.position_mm.model_dump()
    if component.placement_locked and before!=after:
        reject(op,'PLACEMENT_LOCKED','Unlock the component explicitly before movement.')
    # Terminal dictionaries use catalog-local coordinates. Routing applies the
    # component transform; translating these here would apply movement twice.
    terminals = [dict(terminal) for terminal in component.terminals]
    for terminal in terminals:
        for axis in ('x', 'y', 'z'):
            value = terminal.get(axis)
            if type(value) not in (int, float) or not isfinite(value):
                reject(op, 'OPERATION_GEOMETRY', 'Physical terminal coordinates are required for movement.')
    # Validate the full candidate placement before installing even a single field.
    placement = candidate.snapshots.pdm.model_copy(deep=True)
    moved = next(c for c in placement.components if c.id == component.id)
    moved.position = Position3D(**after)
    moved.terminals = terminals
    validate_placement(placement, op,candidate.snapshots.cem)
    if before == after:
        return []
    component.position = moved.position
    component.terminals = terminals
    return ['position_mm']


def rotate_component(candidate, op, choices=None):
    component=physical_target(candidate, op)
    angle=op.parameters.rotation_deg
    if component.placement_locked and component.rotation_deg!=angle:
        reject(op,'PLACEMENT_LOCKED','Unlock the component explicitly before rotation.')
    try:orthogonal_rotation(angle)
    except ValueError as exc:reject(op,'UNSUPPORTED_ROTATION',str(exc))
    if angle != 0 or component.rotation_deg != 0:
        electrical=next(c for c in candidate.snapshots.cem.components if c.id==component.cem_component_id)
        row=choices.components.get(electrical.component_version_id) if choices else None
        if (electrical.engineering_contract is None or not row
                or row.get('engineering_contract') != electrical.engineering_contract.model_dump(mode='json')
                or any(row.get(k)!=getattr(component,k) for k in ('width','height','depth'))):
            reject(op,'UNSUPPORTED_ROTATION','Rotation requires exact-version server-owned catalog evidence.')
        if angle not in permitted_rotations(electrical,component):
            reject(op,'UNSUPPORTED_ROTATION','Catalog or mounting geometry does not permit this orientation.')
    placement=candidate.snapshots.pdm.model_copy(deep=True)
    rotated=next(c for c in placement.components if c.id==component.id)
    rotated.rotation_deg=angle
    validate_placement(placement, op,candidate.snapshots.cem)
    if component.rotation_deg==angle:return []
    component.rotation_deg=angle
    return ['rotation_deg']
