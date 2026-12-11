import { describe, expect, it } from 'vitest';
import fixture from './fixtures/assistant-v1.json';
import type { AssistantResponse } from './assistant';

describe('assistant proposal contract', () => {
  it('shares a proposed operation with the Python decoder without granting approval', () => {
    const response: AssistantResponse = {
      ...fixture, schema_version: '1.0.0', intent: 'operation_proposal',
      authority: 'ADVISORY_ONLY', persisted: false, status: 'REVIEW_REQUIRED',
      rationale: { ...fixture.rationale, kind: 'suggestion' },
      batch: { ...fixture.batch, schema_version: '1.0.0', operations: [{
        ...fixture.batch.operations[0], type: 'MoveComponent',
        origin: { ...fixture.batch.operations[0].origin, kind: 'AI_PROPOSAL' },
        proposal_status: 'PROPOSED', affected_models: ['pdm'],
      }] },
    };
    expect(response).toEqual(fixture);
    expect(response.batch.operations[0].parameters).toEqual({position_mm: {x: 140, y: 200.25, z: 37.5}});
  });
});
