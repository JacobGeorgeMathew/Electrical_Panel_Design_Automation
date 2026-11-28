/** Current-based DB load intent, aligned with backend/app/models/loads.py. */
export type EvidenceState = 'CONFIRMED' | 'ASSUMED' | 'MISSING' | 'DERIVED';
export interface SourceEvidence {
  id: string;
  kind: 'USER' | 'DOCUMENT' | 'METHOD' | 'LEGACY_DEFAULT';
  reference: string;
  locator: string | null;
}
export interface TracedInput<T> {
  value: T | null;
  state: EvidenceState;
  evidence_ids: string[];
}
export interface Quantity<U extends string> extends TracedInput<number> { unit: U; }
export interface Load {
  id: string;
  name: string;
  connected_current: Quantity<'A'>;
  demand_factor: Quantity<'1'>;
  power_factor: Quantity<'1'>;
}
export interface Feeder {
  id: string;
  name: string;
  phase_assignment: TracedInput<'L1' | 'L2' | 'L3' | 'BALANCED_3P'>;
  loads: Load[];
}
export interface LoadSchedule {
  schema_version: '1.0.0';
  feeders: Feeder[];
  environment: {
    ambient_temperature: Quantity<'degC'>;
    altitude: Quantity<'m'>;
    installation_method: TracedInput<string>;
  };
  evidence: SourceEvidence[];
}

export const missingInput = <T>(): TracedInput<T> => ({value: null, state: 'MISSING', evidence_ids: []});
export function newLoad(): Load {
  return {id: crypto.randomUUID(), name: 'Load', connected_current: {...missingInput<number>(), unit: 'A'},
    demand_factor: {...missingInput<number>(), unit: '1'}, power_factor: {...missingInput<number>(), unit: '1'}};
}
export function newFeeder(): Feeder {
  return {id: crypto.randomUUID(), name: 'Feeder', phase_assignment: missingInput(), loads: [newLoad()]};
}
export function newLoadSchedule(): LoadSchedule {
  return {schema_version: '1.0.0', feeders: [], evidence: [], environment: {
    ambient_temperature: {...missingInput<number>(), unit: 'degC'},
    altitude: {...missingInput<number>(), unit: 'm'}, installation_method: missingInput<string>()}};
}
