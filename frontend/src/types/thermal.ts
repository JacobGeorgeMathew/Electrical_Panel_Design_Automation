/** M08 input screening; no approved temperature estimator is enabled. */
export interface ThermalScreen {
  schema_version: 'db-thermal-screen/1';
  method_id: 'M08';
  status: 'UNRESOLVED';
  review_status: 'PENDING_QUALIFIED_REVIEW';
  input_sha256: string;
  catalog_loss_subtotal_w: number | null;
  loss_entries: {
    component_id: string; catalog_id: string; component_version_id: string;
    basis: 'PER_POLE' | 'DEVICE'; current_a: number; ambient_degc: number;
    conditions: string; multiplier: number; loss_w: number; evidence_ids: string[];
  }[];
  estimated_internal_temperature_degc: null;
  estimated_rise_k: null;
  unresolved: {code: string; reference_id: string; message: string}[];
  assumptions: string[];
}
