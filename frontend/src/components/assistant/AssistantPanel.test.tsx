import {act} from 'react';
import {createRoot, type Root} from 'react-dom/client';
import {afterEach, beforeEach, expect, it, vi} from 'vitest';
import {applyAssistantProposal, fetchAssistantProposal} from '../../api/client';
import {useCommandStore} from '../../stores/commandStore';
import {documentFields} from '../../stores/documentStore';
import {useProjectStore} from '../../stores/projectStore';
import type {AssistantProposalApplied, AssistantProposalReview} from '../../types/assistant';
import type {DocumentView} from '../../types/document';
import documentFixture from '../../types/fixtures/document-v1.json';
import {AssistantPanel} from './AssistantPanel';

vi.mock('../../api/client', async importOriginal => ({...await importOriginal<typeof import('../../api/client')>(),
  fetchAssistantProposal: vi.fn(), applyAssistantProposal: vi.fn(),
}));
Object.assign(globalThis, {IS_REACT_ACT_ENVIRONMENT: true});

let host: HTMLDivElement;
let root: Root;
let base: DocumentView;
let review: AssistantProposalReview;

beforeEach(() => {
  vi.resetAllMocks();
  useCommandStore.getState().clear();
  base = {...structuredClone(documentFixture), content_sha256: 'a'.repeat(64)} as DocumentView;
  const candidate = structuredClone(base);
  candidate.snapshots.requirements.items[0].value = 400;
  const batch = {batch_id: 'batch-1', document_id: base.document.document_id, base_sequence: base.document.document_sequence,
    expected_version: base.document.lock_version, base_revision_id: base.document.base_revision_id};
  review = {review_sha256: 'b'.repeat(64), decision: null, record: {
    schema_version: '1.0.0', expires_at: new Date(Date.now() + 60_000).toISOString(),
    evidence: [], versions: {model: 'test-model', prompt: 'test-prompt'},
    proposal: {intent: 'operation_proposal', request_id: 'request-1', proposal_id: 'proposal-1',
      rationale: {kind: 'suggestion', text: 'Review the input value.', citations: [], object_ids: ['voltage']},
      batch: {...batch, operations: [{type: 'UpdateRequirement', operation_id: 'operation-1',
        origin: {kind: 'AI_PROPOSAL', actor_id: 'assistant', proposal_id: 'proposal-1'}, proposal_status: 'PROPOSED',
        preconditions: {snapshot_sha256: base.document.models.requirements.sha256},
        target: {requirement_id: 'voltage'}, parameters: {value: 400}}]}},
    preview: {batch_id: batch.batch_id, base_sequence: batch.base_sequence,
      status: 'PREVIEW', persisted: false, before_content_sha256: base.content_sha256, after_content_sha256: 'c'.repeat(64),
      consequences: {}, changes: [], required_checks: [{code: 'requirement_rules', status: 'UNRESOLVED'}],
      dirty_stages: ['requirements'], candidate},
  }};
  useProjectStore.setState({...documentFields(base), projectId: 'project-1', editSequence: 0,
    hasUnsavedChanges: false, pendingRecovery: null, viewedRevisionId: null,
    isLoadingProject: false, isSaving: false, isGenerating: false});
  host = document.createElement('div');
  document.body.append(host);
  root = createRoot(host);
});

afterEach(() => {act(() => root.unmount()); host.remove();});

const button = (label: string) => Array.from(host.querySelectorAll('button')).find(item => item.textContent?.trim() === label)!;
const openReview = () => {
  const input = host.querySelector('input')!;
  Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value')!.set!.call(input, 'proposal-1');
  act(() => input.dispatchEvent(new Event('input', {bubbles: true})));
  return act(async () => button('Open retained proposal').click());
};

it('aborts a review request and ignores a late reply to the cancelled request', async () => {
  let resolve!: (value: AssistantProposalReview) => void;
  vi.mocked(fetchAssistantProposal).mockImplementation(() => new Promise(done => {resolve = done;}));
  act(() => root.render(<AssistantPanel projectId="project-1"/>));
  await openReview();
  const signal = vi.mocked(fetchAssistantProposal).mock.calls[0][2];
  act(() => button('Cancel request').click());
  await act(async () => resolve(review));
  expect(signal?.aborted).toBe(true);
  expect(host.textContent).toContain('Request cancelled.');
  expect(host.querySelector('[aria-label="Proposal review"]')).toBeNull();
  expect(useProjectStore.getState().document).toBe(base);
});

it('opens an expired review, displays its checks and disables Apply without touching the draft', async () => {
  review.record.expires_at = new Date(Date.now() - 100).toISOString();
  vi.mocked(fetchAssistantProposal).mockResolvedValue(review);
  act(() => root.render(<AssistantPanel projectId="project-1"/>));
  await openReview();
  expect(host.textContent).toContain('This proposal expired');
  expect(host.textContent).toContain('Requirement rules · UNRESOLVED');
  expect(button('Apply proposal').disabled).toBe(true);
  expect(button('Reject proposal').disabled).toBe(false);
  expect(applyAssistantProposal).not.toHaveBeenCalled();
  expect(useProjectStore.getState().document).toBe(base);
});

it('keeps a newer local edit when a single in-flight Apply returns a receipt', async () => {
  let resolve!: (value: AssistantProposalApplied) => void;
  vi.mocked(applyAssistantProposal).mockImplementation(() => new Promise(done => {resolve = done;}));
  const store = useCommandStore.getState();
  const pending = store.applyAssistant('project-1', review);
  await expect(store.applyAssistant('project-1', review)).rejects.toMatchObject({code: 'ASSISTANT_APPLY_BLOCKED'});
  expect(applyAssistantProposal).toHaveBeenCalledOnce();
  expect(applyAssistantProposal).toHaveBeenCalledWith('project-1', review.record.proposal.proposal_id,
    review.review_sha256, `assistant-${review.review_sha256}`);
  const edited = {...useProjectStore.getState().requirementValues, voltage: 380};
  useProjectStore.setState({requirementValues: edited, hasUnsavedChanges: true, editSequence: 1});
  const reply = {approval: {status: 'APPLIED'}, receipt: {result: review.record.preview.candidate}} as AssistantProposalApplied;
  resolve(reply);
  await expect(pending).resolves.toEqual({approval: reply.approval, installed: false});
  expect(useProjectStore.getState().requirementValues).toEqual(edited);
  expect(useProjectStore.getState().document).toBe(base);
  expect(useCommandStore.getState().pending).toBe(false);
});
