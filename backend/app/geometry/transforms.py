"""Orthogonal device transforms, independent of routing and CAD libraries.

PDM position is the unrotated lower corner in enclosure millimetres. Rotate
about the XY centre, then translate; local Z is measured from the mounting
face. Only these explicit Z rotations are supported (no angle normalization).
This mathematical support alone grants no catalog mounting permission.
"""
from itertools import product
from math import isfinite

SUPPORTED_ROTATIONS = (-90, 0, 90, 180)
TOLERANCE_MM = 1e-6
_COS_SIN = {-90: (0, -1), 0: (1, 0), 90: (0, 1), 180: (-1, 0)}


def orthogonal_rotation(angle):
    if type(angle) not in (int, float) or not isfinite(angle) or angle not in _COS_SIN:
        raise ValueError('Unsupported orientation; expected -90, 0, 90 or 180 degrees about Z.')
    return _COS_SIN[angle]


def local_to_enclosure(component, point):
    co, si = orthogonal_rotation(component.rotation_deg)
    values = (*point, component.width, component.height, component.depth,
              component.position.x, component.position.y, component.position.z)
    if len(point) != 3 or any(type(v) not in (int, float) or not isfinite(v) for v in values):
        raise ValueError('Geometry requires finite numeric enclosure millimetres.')
    if min(component.width, component.height, component.depth) <= 0:
        raise ValueError('Device dimensions must be positive.')
    x, y, z = point
    x -= component.width / 2
    y -= component.height / 2
    return (component.position.x + component.width / 2 + co*x - si*y,
            component.position.y + component.height / 2 + si*x + co*y,
            component.position.z + z)


def transformed_box(component, lower, upper):
    return [local_to_enclosure(component, p) for p in product(*zip(lower, upper))]


def component_corners(component):
    return transformed_box(component, (0, 0, 0), (component.width, component.height, component.depth))


def bounds_of(points):
    return tuple(min(p[k] for p in points) for k in range(3)), tuple(max(p[k] for p in points) for k in range(3))


def component_bounds(component):
    orthogonal_rotation(component.rotation_deg)
    x,y,z=component.position.x,component.position.y,component.position.z
    w,h,d=component.width,component.height,component.depth
    if any(type(v) not in (int,float) or not isfinite(v) for v in (x,y,z,w,h,d)) or min(w,h,d)<=0:
        raise ValueError('Device bounds require positive finite dimensions and finite coordinates.')
    # Orthogonal extrema are exact closed forms. Visibility checks call this
    # frequently; reconstructing all eight corners belongs in fixture checks.
    if component.rotation_deg in (0,180):return (x,y,z),(x+w,y+h,z+d)
    return (x+(w-h)/2,y+(h-w)/2,z),(x+(w+h)/2,y+(h+w)/2,z+d)


def component_footprint(component):
    from shapely.geometry import box
    lo, hi = component_bounds(component)
    return box(lo[0], lo[1], hi[0], hi[1])


def terminal_anchor(component, terminal_id):
    terminal = next((t for t in component.terminals if t.get('id') == terminal_id), None)
    if terminal is None:
        raise ValueError(f'Terminal {terminal_id!r} is absent from component {component.cem_component_id}.')
    return local_to_enclosure(component, tuple(terminal.get(k) for k in ('x', 'y', 'z')))
