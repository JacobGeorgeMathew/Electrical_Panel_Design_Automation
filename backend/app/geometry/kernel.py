"""Adapters consume the same bounded server-side assembly, in millimetres."""
from typing import Protocol
import math

from app.models.cad_document import AssemblyInput, BoxFeature, CylinderFeature
from app.persistence.assets import primitive_glb


class GeometryAdapter(Protocol):
    def preview(self, assembly: AssemblyInput) -> bytes: ...


def primitive_descriptors(assembly: AssemblyInput) -> list[dict]:
    primitives = []
    for instance in assembly.instances:
        feature = instance.feature
        item = dict(id=instance.feature_id, object_id=instance.object_id,
                    pdm_component_id=instance.object_id, cem_component_id=instance.cem_component_id,
                    model_version=instance.model_version, type=feature.kind, color=instance.color,
                    position=dict(zip(('x', 'y', 'z'), instance.placement.centre_mm)),
                    rotation_xyzw=instance.placement.quaternion_xyzw)
        if isinstance(feature, BoxFeature):
            item['dimensions'] = dict(zip(('width', 'height', 'depth'), feature.dimensions_mm))
        elif isinstance(feature, CylinderFeature):
            item.update(radius=feature.radius_mm, height=feature.height_mm)
        else:
            item.update(radius=feature.radius_mm, points=[dict(zip(('x', 'y', 'z'), p)) for p in feature.points_mm],
                        route_id=feature.route_id, conductor_id=feature.conductor_id, net_id=feature.net_id)
        primitives.append(item)
    return primitives


class PrimitiveAdapter:
    """Fast existing preview; a mesh never becomes authoritative BREP input."""
    def preview(self, assembly: AssemblyInput) -> bytes:
        return primitive_glb(primitive_descriptors(assembly), generator_version='3')


def expected_primitive_bounds(instance):
    """Independent analytic world bounds for centred boxes and cylinders."""
    feature = instance.feature
    if feature.kind == 'TUBE':
        return None
    x,y,z,w = instance.placement.quaternion_xyzw
    rotation = ((1-2*(y*y+z*z), 2*(x*y-z*w), 2*(x*z+y*w)),
                (2*(x*y+z*w), 1-2*(x*x+z*z), 2*(y*z-x*w)),
                (2*(x*z-y*w), 2*(y*z+x*w), 1-2*(x*x+y*y)))
    if feature.kind == 'BOX':
        extents = [sum(abs(rotation[i][j])*feature.dimensions_mm[j]/2 for j in range(3)) for i in range(3)]
    else:
        extents = [abs(rotation[i][2])*feature.height_mm/2 +
                   feature.radius_mm*math.sqrt(max(0,1-rotation[i][2]**2)) for i in range(3)]
    centre = instance.placement.centre_mm
    return [centre[i]-extents[i] for i in range(3)]+[centre[i]+extents[i] for i in range(3)]
