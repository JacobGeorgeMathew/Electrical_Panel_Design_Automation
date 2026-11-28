/** Prototype screens. MET applies only to the named predicate; review stays pending. */
import type {LoadSchedule} from './loads';
import type {CanonicalEngineeringModel} from './cem';

export type EngineeringUnit = '1'|'A'|'V'|'%'|'mm'|'m'|'mm2'|'ohm/km'|'V/A/km'|'kA RMS'|'kA peak'|'s'|'A2 s'|'Hz';
export interface EngineeringQuantity {
  id: string; key: string; value: number; unit: EngineeringUnit; evidence_ids: string[];
}
export interface MethodCase {
  archetype?: 'DB'; topology?: 'SINGLE_SUPPLY_RADIAL_AC'; waveform?: 'SINUSOIDAL_STEADY_STATE';
  phases: 1|3; voltage_reference: 'LN'|'LL'; frequency_hz: number;
  device_class?: 'FIXED_CIRCUIT_BREAKER'; assembly_id?: string|null; rating_configuration_id?: string|null;
  cable_id?: string|null; cable_version?: string|null; table_row_id?: string|null;
  route_id?: string|null; connection_id?: string|null;
  device_id?: string|null; device_version?: string|null;
}
export interface EngineeringMethodRequest {
  method_id: 'M02'|'M03'|'M04'|'M05'; method_version?: '0.2.0'; variant?: 'RX'|'COEFFICIENT';
  case: MethodCase; quantities?: EngineeringQuantity[]; evidence_ids?: string[];
}
export interface EngineeringIssue {code: string; reference_id: string; message: string}
export interface MethodScreen {
  method_id: string; method_version: '0.2.0'; rule_version: 'db-numeric-screens-1';
  source_ids: string[]; input_sha256: string; input_ids: string[]; evidence_ids: string[];
  status: 'CALCULATED'|'MET'|'VIOLATED'|'UNRESOLVED'; review_status: 'PENDING_QUALIFIED_REVIEW';
  intermediate_results: {key: string; value: number; unit: EngineeringUnit}[];
  checks: [string, boolean][]; unresolved: EngineeringIssue[];
}
export interface FeederConstraint {
  feeder_id: string; cable_id: string; cable_version: string; capacity_a?: number|null;
  prospective_fault_ka?: number|null; applied_voltage_v: number; frequency_hz: number; evidence_ids: string[];
}
export interface CatalogLock {feeder_id: string; catalog_id: string; component_version_id: string}
export interface CandidateDecision {
  catalog_id: string; component_version_id: string|null; status: 'ADMISSIBLE'|'REJECTED'|'UNRESOLVED'; reasons: string[];
}
export interface FeederSelection {
  feeder_id: string; component_id: string; phase_assignment: 'L1'|'L2'|'L3'|'BALANCED_3P'; design_current_a: number;
  selected_catalog_id: string|null; component_version_id: string|null;
  alternatives: CandidateDecision[]; rejected: CandidateDecision[];
  status: 'FEASIBLE_SCREEN'|'INFEASIBLE'|'UNRESOLVED'; locked: boolean; rationale: string;
}
export interface SelectionReport {
  algorithm_version: 'db-constrained-selection-1'; method_version: '0.2.0'; rule_version: 'db-numeric-screens-1';
  catalog_sha256: string; input_sha256: string; review_status: 'PENDING_QUALIFIED_REVIEW';
  feeders: FeederSelection[]; status: 'FEASIBLE_SCREEN'|'INFEASIBLE'|'UNRESOLVED';
}
export interface ModulePort {terminal_id: string; role: 'L1'|'L2'|'L3'|'N'|'PE'; side: 'LINE'|'LOAD'; circuit_id?: string|null}
export interface DBModule {
  id: string; kind: 'SOURCE'|'INCOMER'|'PHASE_BAR'|'NEUTRAL_BAR'|'PE_BAR'|'BREAKER'|'OUTLET'|'SPD';
  component_id: string; component_version_id: string; ports: ModulePort[];
}
export interface DBFunctionalIntent {
  schema_version?: 'db-functional-1'; supply_id: string; phases: 1|3; voltage_v: number; modules: DBModule[];
  feeders: {id: string; phase_assignment: 'L1'|'L2'|'L3'|'BALANCED_3P'; breaker_module_id: string; outlet_module_id: string; neutral_required: boolean}[];
  equivalences?: {id: string; members: [string,string][]; evidence_id?: string|null}[];
  capacities?: {component_id: string; terminal_id: string; configuration_id: string; max_conductors: number;
    min_section_mm2: number; max_section_mm2: number; material: 'COPPER'|'ALUMINIUM'; evidence_id: string}[];
  conductor_material: 'COPPER'|'ALUMINIUM'; conductor_section_mm2: number; conductor_evidence_id: string; evidence_ids: string[];
  conductor_overrides?: {connection_id: string; material: 'COPPER'|'ALUMINIUM'; section_mm2: number; evidence_id: string}[];
}
export interface ERCReport {
  algorithm_version: 'db-erc-1'; rule_version: 'db-terminal-path-rules-1'; input_sha256: string;
  status: 'MET'|'VIOLATED'|'UNRESOLVED'; review_status: 'PENDING_QUALIFIED_REVIEW';
  issues: {code: string; status: 'FAIL'|'UNRESOLVED'; object_ids: string[]; source_ids: string[]; requirement_ids: string[]; message: string}[];
  checked_connection_ids: string[]; protected_feeder_ids: string[];
}
export interface DBEngineeringPreviewRequest {
  schema_version?: 'db-preview-1'; load_schedule: LoadSchedule; phases: 1|3; scenario_id: string; reserve?: EngineeringQuantity|null;
  calculations?: {subject_id: string; request: EngineeringMethodRequest}[]; constraints?: FeederConstraint[];
  locks?: CatalogLock[]; preferred_catalog_ids?: string[]; topology?: DBFunctionalIntent|null;
  module_instances?: {component_id: string; catalog_id: string; component_version_id: string}[]; include_schematic?: boolean;
}
export interface DBEngineeringPreview {
  schema_version: 'db-preview-1'; engine_version: 'db-prototype-preview-1';
  engineering_status: 'UNRESOLVED'|'VIOLATED'; review_status: 'PENDING_QUALIFIED_REVIEW';
  demand: MethodScreen; calculations: {subject_id: string; result: MethodScreen}[];
  selection: SelectionReport|null; cem: CanonicalEngineeringModel|null; erc: ERCReport|null;
  schematic: Record<string, unknown>|null; unresolved: EngineeringIssue[];
}
