"""Server-derived exact geometry boundary; never accepts scripts or frontend meshes."""
import math
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, FiniteFloat, model_validator

from app.models.identity import StableID

PositiveLength = Annotated[FiniteFloat, Field(gt=0, le=100000)]
Coordinate = Annotated[FiniteFloat, Field(ge=-100000, le=100000)]
Vector = tuple[Coordinate, Coordinate, Coordinate]
Digest = Annotated[str, Field(pattern=r'^[0-9a-f]{64}$')]


class GeometryContract(BaseModel):
    model_config = ConfigDict(extra='forbid', frozen=True)


class GeometryTolerance(GeometryContract):
    bounds_mm: Literal[0.05] = 0.05
    volume_relative: Literal[0.000001] = 0.000001
    volume_floor_mm3: Literal[0.000001] = 0.000001
    tessellation_mm: Annotated[FiniteFloat, Field(ge=.01, le=1)] = .1


class KernelPin(GeometryContract):
    adapter: Literal['freecad-headless'] = 'freecad-headless'
    version: Literal['1.0.2'] = '1.0.2'
    occt: Literal['7.8.1'] = '7.8.1'
    archive_sha256: Literal['e00be00ad9fdb12b05c5002bfd1aa2ea8126f2c1d4e2fb603eb7423b72904f61'] = 'e00be00ad9fdb12b05c5002bfd1aa2ea8126f2c1d4e2fb603eb7423b72904f61'


class Placement(GeometryContract):
    centre_mm: Vector = (0, 0, 0)
    quaternion_xyzw: tuple[FiniteFloat, FiniteFloat, FiniteFloat, FiniteFloat] = (0, 0, 0, 1)

    @model_validator(mode='after')
    def unit_quaternion(self):
        if abs(sum(q*q for q in self.quaternion_xyzw)-1) > 1e-8:
            raise ValueError('A unit quaternion is required.')
        return self


class BoxFeature(GeometryContract):
    kind: Literal['BOX'] = 'BOX'
    dimensions_mm: tuple[PositiveLength, PositiveLength, PositiveLength]


class CylinderFeature(GeometryContract):
    kind: Literal['CYLINDER'] = 'CYLINDER'
    radius_mm: PositiveLength
    height_mm: PositiveLength


class SweepSegment(GeometryContract):
    kind: Literal['LINE','ARC']
    start_mm: Vector
    end_mm: Vector
    mid_mm: Vector | None = None
    radius_mm: PositiveLength | None = None

    @model_validator(mode='after')
    def bounded_curve(self):
        if math.dist(self.start_mm,self.end_mm)<1e-7:
            raise ValueError('A segment needs distinct endpoints.')
        if self.kind=='LINE':
            if self.mid_mm is not None or self.radius_mm is not None:raise ValueError('Line parameters differ.')
        else:
            if self.mid_mm is None or self.radius_mm is None:raise ValueError('Arc parameters missing.')
            a,b,c=self.start_mm,self.mid_mm,self.end_mm
            u,v=[b[k]-a[k] for k in range(3)],[c[k]-a[k] for k in range(3)]
            cross=(u[1]*v[2]-u[2]*v[1],u[2]*v[0]-u[0]*v[2],u[0]*v[1]-u[1]*v[0])
            area2=math.sqrt(sum(x*x for x in cross))
            if area2<1e-10:raise ValueError('Arc is collinear.')
            actual=math.dist(a,b)*math.dist(b,c)*math.dist(a,c)/(2*area2)
            if abs(actual-self.radius_mm)>1e-6 or abs(math.dist(a,b)-math.dist(b,c))>1e-6:
                raise ValueError('Arc radius/midpoint differs.')
            if sum((b[k]-a[k])*(b[k]-c[k]) for k in range(3))>=0:
                raise ValueError('Only minor fillet arcs are supported.')
        return self


class SweepFeature(GeometryContract):
    kind: Literal['TUBE'] = 'TUBE'
    points_mm: Annotated[tuple[Vector, ...], Field(min_length=2, max_length=4096)]
    radius_mm: PositiveLength
    route_id: StableID
    conductor_id: StableID
    net_id: StableID
    segments: Annotated[tuple[SweepSegment,...],Field(max_length=4096)] | None = Field(
        default=None,exclude_if=lambda value:value is None)

    @model_validator(mode='after')
    def distinct_points(self):
        if any(math.dist(a, b) < 1e-7 for a, b in zip(self.points_mm, self.points_mm[1:])):
            raise ValueError('A sweep cannot contain zero-length segments.')
        if self.segments is not None:
            if not self.segments or math.dist(self.segments[0].start_mm,self.points_mm[0])>1e-7 or math.dist(
                    self.segments[-1].end_mm,self.points_mm[-1])>1e-7:
                raise ValueError('Analytic spine endpoints differ from saved geometry.')
            if any(math.dist(a.end_mm,b.start_mm)>1e-7 for a,b in zip(self.segments,self.segments[1:])):
                raise ValueError('Analytic spine is disconnected.')
            if any(s.kind=='ARC' and s.radius_mm<=self.radius_mm for s in self.segments):
                raise ValueError('Analytic fillet has no positive inner radius.')
        return self


Feature = Annotated[BoxFeature | CylinderFeature | SweepFeature, Field(discriminator='kind')]


class GeometryInstance(GeometryContract):
    feature_id: StableID
    object_id: StableID
    pdm_id: StableID
    parent_id: StableID
    cem_component_id: StableID | None = None
    model_version: StableID
    dependencies: tuple[StableID, ...] = ()
    placement: Placement = Field(default_factory=Placement)
    feature: Feature
    color: Annotated[str, Field(pattern=r'^#[0-9A-Fa-f]{6}$')] = '#94A3B8'

    @model_validator(mode='after')
    def sweep_world_frame(self):
        if isinstance(self.feature, SweepFeature) and self.placement != Placement():
            raise ValueError('Saved sweeps already use enclosure coordinates.')
        return self


class AssemblyInput(GeometryContract):
    schema_version: Literal['panel-assembly-1'] = 'panel-assembly-1'
    feature_version: Literal['panel-features-1', 'panel-features-2'] = 'panel-features-2'
    units: Literal['mm'] = 'mm'
    axes: Literal['right-handed-enclosure-XYZ'] = 'right-handed-enclosure-XYZ'
    primitive_origin: Literal['centre; cylinder-axis=+Z; sweep=enclosure'] = 'centre; cylinder-axis=+Z; sweep=enclosure'
    pdm_id: StableID
    revision_id: StableID
    pdm_sha256: Digest
    kernel: KernelPin = Field(default_factory=KernelPin)
    tolerance: GeometryTolerance = Field(default_factory=GeometryTolerance)
    instances: Annotated[tuple[GeometryInstance, ...], Field(min_length=1, max_length=10000)]

    @model_validator(mode='after')
    def references(self):
        features = {i.feature_id for i in self.instances}
        if len(features) != len(self.instances):
            raise ValueError('Feature IDs must be unique.')
        if any(i.pdm_id != self.pdm_id or i.parent_id != self.pdm_id or i.object_id == self.pdm_id for i in self.instances):
            raise ValueError('Assembly ownership reference is missing.')
        models = {}
        for instance in self.instances:
            if models.setdefault(instance.object_id, instance.model_version) != instance.model_version:
                raise ValueError('An object must pin one exact model version.')
        seen = set()
        for instance in self.instances:
            if not set(instance.dependencies) <= seen:
                raise ValueError('Features must follow their dependency order.')
            seen.add(instance.feature_id)
        return self
