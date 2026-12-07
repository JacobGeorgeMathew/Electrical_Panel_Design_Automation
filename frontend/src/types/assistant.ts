/** Design contract only. No provider transport or approval authority. */
import type { Operation, OperationPreviewRequest } from './operations';

export interface AssistantStatement {
  kind: 'stored_fact' | 'assumption' | 'unavailable' | 'suggestion';
  text: string;
  citations: { source_id: string; version: string; sha256: string; start: number; end: number }[];
  object_ids: string[];
}
interface AssistantBase {
  schema_version?: '1.0.0'; request_id: string;
  persisted?: false; authority?: 'ADVISORY_ONLY';
}
export type AssistantOperation = Extract<Operation, { type:
  'UpdateRequirement' | 'MoveComponent' | 'SetPlacementLock' | 'ChangeComponentRating' |
  'ResizeEnclosure' | 'OptimizePlacement' | 'MoveSymbol' | 'UpdateSchematicLabel' }>;
export type AssistantResponse = AssistantBase & (
  | { intent: 'requirement_question'; questions: { requirement_id: string;
      reason: 'missing' | 'ambiguous_unit' | 'conflicting' | 'unsupported'; question: string;
      expected_unit: 'V' | 'A' | 'W' | 'kW' | 'Hz' | 'mm' | 'count' | 'none' | 'unknown' }[] }
  | { intent: 'explanation'; statements: AssistantStatement[] }
  | { intent: 'design_review'; findings: { check_id: string;
      observed_status: 'PASS' | 'FAIL' | 'UNRESOLVED' | 'NOT_APPLICABLE'; explanation: AssistantStatement }[] }
  | { intent: 'candidate_recommendation'; candidates: { candidate_id: string; rationale: AssistantStatement }[] }
  | { intent: 'operation_proposal'; proposal_id: string; status?: 'REVIEW_REQUIRED'; rationale: AssistantStatement;
      batch: Omit<OperationPreviewRequest, 'operations'> & { operations: [AssistantOperation] } }
);
export interface AssistantUnavailable {
  schema_version?: '1.0.0'; request_id: string; status?: 'UNAVAILABLE'; persisted?: false;
  code: 'PROVIDER_UNAVAILABLE' | 'TIMEOUT' | 'RATE_LIMITED' | 'BUDGET_EXCEEDED' |
    'CANCELLED' | 'INVALID_OUTPUT' | 'CONTEXT_UNAVAILABLE';
  message?: 'Assistant unavailable. Continue with manual editing and deterministic validation.';
}
