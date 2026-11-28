"""Fail closed for rotated engineering; permission comes from exact catalog data."""
from app.geometry.transforms import orthogonal_rotation


def mounting_geometry(component):
    contract = component.engineering_contract
    if contract is None or contract.mounting is None:
        return None
    permissions = contract.mounting.permitted_mountings
    if permissions.state != 'REVIEWED':
        return None
    option = next((m for m in permissions.value if m.code == component.mounting), None)
    if option is None or option.geometry is None or option.geometry.state != 'REVIEWED':
        return None
    return option.geometry.value


def permitted_rotations(component, physical):
    contract = component.engineering_contract
    geometry = mounting_geometry(component)
    if (not component.component_version_id or not contract or not geometry
            or physical.mounting_constraint != geometry.constraint
            or physical.access_envelopes != geometry.access_envelopes):
        return ()
    mounting = contract.mounting
    if mounting.permitted_orientations.state != 'REVIEWED':
        return ()
    terminals = {t.id: t for t in contract.terminals or []}
    if set(terminals) != {t['id'] for t in physical.terminals}:
        return ()
    for terminal in physical.terminals:
        record = terminals[terminal['id']].position
        if record.state != 'REVIEWED' or any(terminal.get(k) != getattr(record.value,k) for k in ('x','y','z')):
            return ()
    angles = []
    for orientation in mounting.permitted_orientations.value:
        if orientation.x != 0 or orientation.y != 0:
            continue
        try:
            orthogonal_rotation(orientation.z)
        except ValueError:
            continue
        # A point datum does not validate a rotated DIN clip/rail axis. Only
        # plate-mounted nonzero rotations have been qualified by this backend.
        if geometry.constraint.interface=='DIN' and orientation.z!=0:
            continue
        angles.append(orientation.z)
    return tuple(sorted(set(angles)))


def validate_rotations(pdm, cem):
    electrical = {c.id: c for c in cem.components}
    for physical in pdm.components:
        orthogonal_rotation(physical.rotation_deg)
        component = electrical.get(physical.cem_component_id)
        if physical.rotation_deg == 0:
            mounting=component.engineering_contract.mounting if component and component.engineering_contract else None
            if mounting and mounting.permitted_orientations.state=='REVIEWED' and not any(
                o.x==0 and o.y==0 and o.z==0 for o in mounting.permitted_orientations.value):
                raise ValueError('Zero orientation is explicitly excluded by the pinned catalog permissions.')
            continue  # Absent historical permission remains a prototype assumption.
        if component is None or physical.rotation_deg not in permitted_rotations(component,physical):
            raise ValueError('Rotated device lacks exact-version reviewed mounting, terminal and orientation data.')
