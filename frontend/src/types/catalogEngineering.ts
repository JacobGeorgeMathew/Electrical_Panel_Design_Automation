/** Version-pinned evidence only; review metadata does not establish DB release eligibility. */
export type CatalogValue<T> =
  | {state: 'MISSING'; value: null; evidence_ids: string[]}
  | {state: 'UNVERIFIED' | 'REVIEWED'; value: T; evidence_ids: string[]};

export interface CatalogReview {
  reviewer: string;
  reviewed_at: string;
  decision_reference: string;
  scope: string;
}

export interface CatalogEvidence {
  id: string;
  kind: 'MANUFACTURER' | 'TEST' | 'ENGINEERING_DECISION' | 'LEGACY_NOMINAL';
  reference: string;
  locator: string | null;
  source_sha256: string | null;
  usage_permission_reference: string | null;
  review: CatalogReview | null;
}

export interface CatalogQuantity<U extends string> {value: number; unit: U;}
export interface TerminalPosition {
  x: number; y: number; z: number; unit: 'mm'; datum: 'COMPONENT_LOCAL_ORIGIN';
}
export interface AmpacityRating {
  current: CatalogQuantity<'A'>;
  ambient_temperature: CatalogQuantity<'degC'>;
  conductor_temperature_limit: CatalogQuantity<'degC'>;
  installation_method: string;
  loaded_conductors: number;
  conditions: string;
}
export interface ConductorCatalogData {
  material: CatalogValue<string>;
  construction: CatalogValue<string>;
  insulation: CatalogValue<string>;
  cross_section: CatalogValue<CatalogQuantity<'mm2'>>;
  outside_diameter: CatalogValue<CatalogQuantity<'mm'>>;
  minimum_bend_radius: CatalogValue<CatalogQuantity<'mm'>>;
  bend_conditions: CatalogValue<string>;
  ampacity: CatalogValue<AmpacityRating[]>;
}
export interface TerminalCapacity {
  conductor_material: string;
  conductor_class: string;
  termination: string;
  conductor_count: number;
  minimum_cross_section: CatalogQuantity<'mm2'>;
  maximum_cross_section: CatalogQuantity<'mm2'>;
  current: CatalogQuantity<'A'>;
  conditions: string;
}
export interface TerminalCatalogData {
  id: string;
  position: CatalogValue<TerminalPosition>;
  capacities: CatalogValue<TerminalCapacity[]>;
}
export interface PermittedOrientation {
  x: number; y: number; z: number; unit: 'deg'; rotation_order: 'XYZ';
}
export interface MountingOption {code: string; interface: string; conditions: string;
  geometry?: CatalogValue<{constraint:NonNullable<import('./pdm').PhysicalComponent['mounting_constraint']>;
    access_envelopes:NonNullable<import('./pdm').PhysicalComponent['access_envelopes']>}>;
}
export interface MountingCatalogData {
  permitted_mountings: CatalogValue<MountingOption[]>;
  permitted_orientations: CatalogValue<PermittedOrientation[]>;
}
export interface HeatLossRating {
  loss: CatalogQuantity<'W'>;
  basis: 'PER_POLE' | 'DEVICE' | 'ASSEMBLY';
  reference_current: CatalogQuantity<'A'>;
  ambient_temperature: CatalogQuantity<'degC'>;
  conditions: string;
}
export interface EngineeringCatalogContract {
  schema_version: '1.0.0';
  conductor: ConductorCatalogData | null;
  terminals: TerminalCatalogData[] | null;
  mounting: MountingCatalogData | null;
  heat_loss: CatalogValue<HeatLossRating[]>;
  evidence: CatalogEvidence[];
  enclosure?:CatalogValue<{unit:'mm';mounting_plate_width:number;mounting_plate_height:number;
    mounting_plate_offset_x:number;mounting_plate_offset_y:number;mounting_plate_offset_z:number;
    ip_rating:string;max_thermal_dissipation:number;zones:import('./pdm').PhysicalZone[]}>;
  duct?:CatalogValue<{internal_width_mm:number;internal_depth_mm:number;maximum_fill_pct:number;
    minimum_wire_separation_mm:number;permitted_class_groups:string[][];wall_mm?:number}>;
}
