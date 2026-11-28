from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field, ConfigDict, model_validator
from app.models.catalog_evidence import CatalogValue, CatalogEvidence
from app.models.identity import ContractModel, StableID, require_reference, unique_ids


class Position3D(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False)
    x: float
    y: float
    z: float


class PhysicalZone(BaseModel):
    name: str
    x_min: float
    x_max: float
    y_min: float
    y_max: float
    z_min: float = 0.0
    z_max: float = 300.0


class EnclosureSpec(BaseModel):
    id: str
    name: str
    width: float
    height: float
    depth: float
    ip_rating: str
    mounting_plate_width: float
    mounting_plate_height: float
    mounting_plate_offset_x: float
    mounting_plate_offset_y: float
    mounting_plate_offset_z: float
    max_thermal_dissipation: float
    zones: List[PhysicalZone] = Field(default_factory=list)


class MountingConstraint(BaseModel):
    """Explicit mounting datum; absent on historical/nominal geometry.

    DIN support is the rail's longitudinal axis at y + offset_y and
    z + profile_depth + offset_z. PLATE support is its surface at plate_z
    + offset_z. Offsets are supplied data, never inferred from case size.
    """
    model_config = ConfigDict(extra='forbid', allow_inf_nan=False)
    interface: str = Field(pattern='^(DIN|PLATE)$')
    local_anchor: Position3D
    support_offset_y_mm: float = 0
    support_offset_z_mm: float = 0


class AccessEnvelope(BaseModel):
    model_config = ConfigDict(extra='forbid', allow_inf_nan=False)
    local_min: Position3D
    local_max: Position3D


class PhysicalComponent(BaseModel):
    id: str  # PDM component ID (e.g., PDM-QF001)
    cem_component_id: str  # References CEM component (e.g., QF001)
    name: str
    category: str
    position: Position3D
    width: float
    height: float
    depth: float
    rotation_deg: float = 0.0
    rail_id: Optional[str] = None
    zone_name: str
    heat_loss_watts: float
    cad_model: str
    cad_model_version_id: Optional[str] = None
    preview_asset: Optional[Dict[str, Any]] = None
    color_hex: str = "#3B82F6"
    terminals: List[Dict[str, Any]] = Field(default_factory=list)
    geometry: List[Dict[str, Any]] = Field(default_factory=list)
    # Omit absent additions so immutable historic snapshot hashes stay intact.
    mounting_constraint: Optional[MountingConstraint] = Field(default=None, exclude_if=lambda v: v is None)
    access_envelopes: Optional[List[AccessEnvelope]] = Field(default=None, exclude_if=lambda v: v is None)
    placement_locked: Optional[bool] = Field(default=None, exclude_if=lambda v: v is None)


class DINRail(BaseModel):
    id: str
    label: str
    x: float
    y: float
    z: float
    length: float
    profile_height: float = 35.0
    profile_depth: float = 7.5
    orientation: str = "HORIZONTAL"  # "HORIZONTAL", "VERTICAL"


class DuctSection(ContractModel):
    internal_width_mm: float = Field(strict=True,gt=0)
    internal_depth_mm: float = Field(strict=True,gt=0)
    maximum_fill_pct: float = Field(strict=True,gt=0,le=100)
    minimum_wire_separation_mm: float = Field(strict=True,ge=0)
    permitted_class_groups: List[List[StableID]] = Field(min_length=1)
    wall_mm: Optional[float] = Field(default=None,strict=True,ge=0,exclude_if=lambda v:v is None)

    @model_validator(mode='after')
    def nonempty_groups(self):
        if any(not group for group in self.permitted_class_groups):raise ValueError('Segregation groups cannot be empty.')
        return self


class DuctCapacityContract(ContractModel):
    component_version_id: StableID
    section: CatalogValue[DuctSection]
    evidence: List[CatalogEvidence]

    @model_validator(mode='after')
    def reviewed_sources(self):
        sources={s.id:s for s in self.evidence}
        unique_ids((s.id for s in self.evidence),'duct.evidence')
        for identity in self.section.evidence_ids:
            require_reference(identity,sources,'duct.evidence')
            if self.section.state=='REVIEWED' and sources[identity].review is None:
                raise ValueError('Reviewed duct section requires reviewed source evidence.')
        return self


class CableDuct(BaseModel):
    id: str
    label: str
    x: float
    y: float
    z: float
    width: float
    height: float
    depth: float
    capacity_pct: float = 0.0
    catalog_id: str = ""
    component_version_id: Optional[str] = None
    orientation: str = "HORIZONTAL"
    wall_mm: float = 2.0
    usable_area_mm2: float = 0.0
    max_fill_pct: float = 40.0
    wire_area_mm2: float = 0.0
    route_ids: List[str] = Field(default_factory=list)
    allowed_wire_classes: List[str] = Field(default_factory=list)
    capacity_contract: Optional[DuctCapacityContract] = Field(default=None,exclude_if=lambda v:v is None)


class PanelAccessory(BaseModel):
    id: str
    catalog_id: str
    component_version_id: Optional[str] = None
    name: str
    category: str
    parent_id: str = "ENCLOSURE"
    position: Position3D
    width: float
    height: float
    depth: float
    material: str = ""
    color_hex: str = "#CBD5E1"
    parameters: Dict[str, Any] = Field(default_factory=dict)


class BusbarAssembly(BaseModel):
    id: str
    label: str
    x: float
    y: float
    z: float
    width: float
    height: float
    depth: float
    rating_a: float


class Waypoint3D(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False)
    x: float
    y: float
    z: float


class WireGeometry(BaseModel):
    id: str
    route_id: str
    cad_object_id: str
    centerline: List[Waypoint3D]
    diameter_mm: float = Field(gt=0, allow_inf_nan=False)
    centerline_length_mm: float = Field(default=0,ge=0,allow_inf_nan=False)
    duct_entry_index: Optional[int] = None
    duct_exit_index: Optional[int] = None
    backend: str = 'sampled-circular-fillets-v1'
    status: str = 'UNRESOLVED'
    bend_radii_mm: List[float] = Field(default_factory=list)
    checks: List[Dict[str, Any]] = Field(default_factory=list)


class WireRoute(BaseModel):
    id: str
    net_id: str
    net_name: str
    from_component: str
    from_terminal: str
    to_component: str
    to_terminal: str
    wire_class: str  # "POWER", "CONTROL", "PE", "NEUTRAL"
    waypoints: List[Waypoint3D] = Field(default_factory=list)
    length_mm: float
    bend_count: int
    color_hex: str = "#EF4444"
    duct_ids: List[str] = Field(default_factory=list)
    duct_entry_index: Optional[int] = None
    duct_exit_index: Optional[int] = None
    wire_diameter_mm: float = Field(default=3.0,gt=0,allow_inf_nan=False)
    conductor_id: Optional[str] = None
    dimension_source: str = 'legacy-estimate'
    minimum_bend_radius_mm: Optional[float] = Field(default=None, gt=0, allow_inf_nan=False)
    routing_algorithm: str = 'legacy-jps-theta'
    routing_config: Dict[str, Any] = Field(default_factory=dict)
    status: str = 'UNRESOLVED'
    geometry: Optional[WireGeometry] = None
    validation_checks: List[Dict[str, Any]] = Field(default_factory=list)


class ClearanceEnvelope(BaseModel):
    component_id: str
    x_min: float
    x_max: float
    y_min: float
    y_max: float
    z_min: float
    z_max: float


class ValidationViolation(BaseModel):
    type: str  # "CLEARANCE", "OVERLAP", "BOUNDARY", "THERMAL", "DUCT_CAPACITY"
    severity: str  # "CRITICAL", "WARNING", "INFO"
    object_a: str
    object_b: Optional[str] = None
    required_value: float
    actual_value: float
    unit: str
    message: str


class DesignValidationPolicy(BaseModel):
    version: str = 'strict-v1'
    din_clearance_mm: float = Field(default=4.0, ge=0)
    plate_clearance_mm: float = Field(default=20.0, ge=0)
    wire_clearance_mm: float = Field(default=5.0, ge=0)
    thermal_density_limit_w_per_l: float = Field(default=0.45, gt=0)

    @classmethod
    def from_layout(cls, config):
        return cls(din_clearance_mm=config.device_gap_x, plate_clearance_mm=config.plate_clearance,
            wire_clearance_mm=max(config.wire_clearance,config.grid_mm),
            thermal_density_limit_w_per_l=config.thermal_density_limit_w_per_l)


class PhysicalDesignModel(BaseModel):
    id: str
    project_id: str
    panel_id: str
    enclosure_id: str
    enclosure_width: float
    enclosure_height: float
    enclosure_depth: float
    ip_rating: str
    mounting_plate_x: float = 0.0
    mounting_plate_y: float = 0.0
    mounting_plate_z: float = 0.0
    mounting_plate_width: Optional[float] = None
    mounting_plate_height: Optional[float] = None
    
    zones: List[PhysicalZone] = Field(default_factory=list)
    components: List[PhysicalComponent] = Field(default_factory=list)
    rails: List[DINRail] = Field(default_factory=list)
    ducts: List[CableDuct] = Field(default_factory=list)
    accessories: List[PanelAccessory] = Field(default_factory=list)
    construction: Dict[str, Any] = Field(default_factory=dict)
    busbars: List[BusbarAssembly] = Field(default_factory=list)
    routes: List[WireRoute] = Field(default_factory=list)
    clearances: List[ClearanceEnvelope] = Field(default_factory=list)
    validation_results: List[ValidationViolation] = Field(default_factory=list)
    validation_policy: DesignValidationPolicy = Field(default_factory=DesignValidationPolicy)
    
    total_heat_loss_watts: float = 0.0
    thermal_density_index: float = 0.0
