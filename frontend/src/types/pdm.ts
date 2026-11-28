export interface Position3D {
  x: number;
  y: number;
  z: number;
}

export interface PhysicalZone {
  name: string;
  x_min: number;
  x_max: number;
  y_min: number;
  y_max: number;
  z_min?: number;
  z_max?: number;
}

export interface PhysicalComponent {
  id: string;
  cem_component_id: string;
  name: string;
  category: string;
  position: Position3D;
  width: number;
  height: number;
  depth: number;
  rotation_deg?: number;
  rail_id?: string;
  zone_name: string;
  heat_loss_watts: number;
  cad_model: string;
  cad_model_version_id?: string;
  preview_asset?: import('./api').Artifact | null;
  color_hex: string;
  terminals: { id: string; x: number; y: number; z: number; [key: string]: any }[];
  geometry?: PanelPrimitive[];
  mounting_constraint?: {interface:'DIN'|'PLATE';local_anchor:Position3D;support_offset_y_mm:number;support_offset_z_mm:number};
  access_envelopes?: {local_min:Position3D;local_max:Position3D}[];
  placement_locked?: boolean;
}

export interface PanelPrimitive {
  id: string; name: string; type: string; position: Position3D; color: string;
  dimensions?: { width: number; height: number; depth: number };
  radius?: number; height?: number; opacity?: number; rotation_xyzw?: [number,number,number,number];
  assembly_group?: string; object_id?: string;
}
export interface CableDuct {
  id: string; label: string; x: number; y: number; z: number; width: number; height: number; depth: number;
  catalog_id: string; component_version_id?: string; orientation: string; wall_mm: number;
  capacity_pct: number; max_fill_pct: number; wire_area_mm2: number; usable_area_mm2: number; route_ids: string[];
  capacity_contract?: {component_version_id:string;section:import('./catalogEngineering').CatalogValue<{
    internal_width_mm:number;internal_depth_mm:number;maximum_fill_pct:number;minimum_wire_separation_mm:number;permitted_class_groups:string[][];wall_mm?:number}>;
    evidence:import('./catalogEngineering').CatalogEvidence[]};
}
export interface PanelAccessory {
  id: string; catalog_id: string; component_version_id?: string; name: string; category: string;
  parent_id: string; position: Position3D; width: number; height: number; depth: number;
  material: string; color_hex: string; parameters: Record<string,any>;
}

export interface DINRail {
  id: string;
  label: string;
  x: number;
  y: number;
  z: number;
  length: number;
  profile_height: number;
  profile_depth: number;
  orientation?: string;
}

export interface Waypoint3D {
  x: number;
  y: number;
  z: number;
}

export interface WireRoute {
  id: string;
  net_id: string;
  net_name: string;
  from_component: string;
  from_terminal: string;
  to_component: string;
  to_terminal: string;
  wire_class: 'POWER' | 'CONTROL' | 'SIGNAL' | 'PE' | 'NEUTRAL';
  waypoints: Waypoint3D[];
  length_mm: number;
  bend_count: number;
  color_hex: string;
  conductor_id?: string; dimension_source?: string; status?: string; routing_algorithm?: string;
  geometry?: { id:string; route_id:string; centerline:Waypoint3D[]; centerline_length_mm?:number; diameter_mm:number; status:string; bend_radii_mm:number[]; checks:{status:string;message:string;type:string}[] };
  duct_ids?: string[]; duct_entry_index?: number; duct_exit_index?: number; wire_diameter_mm?: number;
}

export interface ValidationViolation {
  type: string;
  severity: 'CRITICAL' | 'WARNING' | 'INFO';
  object_a: string;
  object_b?: string;
  required_value: number;
  actual_value: number;
  unit: string;
  message: string;
}

export interface DesignValidationPolicy {
  version: string;
  din_clearance_mm: number;
  plate_clearance_mm: number;
  wire_clearance_mm: number;
  thermal_density_limit_w_per_l: number;
}

export interface PhysicalDesignModel {
  id: string;
  project_id: string;
  panel_id: string;
  enclosure_id: string;
  enclosure_width: number;
  enclosure_height: number;
  enclosure_depth: number;
  ip_rating: string;
  mounting_plate_x: number;
  mounting_plate_y: number;
  mounting_plate_z: number;
  mounting_plate_width?: number;
  mounting_plate_height?: number;
  zones: PhysicalZone[];
  components: PhysicalComponent[];
  rails: DINRail[];
  ducts?: CableDuct[];
  accessories?: PanelAccessory[];
  construction?: Record<string,any>;
  routes: WireRoute[];
  validation_results: ValidationViolation[];
  validation_policy?: DesignValidationPolicy;
  total_heat_loss_watts: number;
  thermal_density_index: number;
}
