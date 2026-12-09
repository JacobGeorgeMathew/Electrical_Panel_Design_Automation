import {useEffect, useRef, useState, type FormEvent} from 'react';
import {ApiError, fetchAssistantProposal, previewAssistantRequirement, rejectAssistantProposal} from '../../api/client';
import {matchesAssistantBase, useCommandStore} from '../../stores/commandStore';
import {recomputeAvailability} from '../../stores/documentStore';
import {useProjectStore} from '../../stores/projectStore';
import type {AssistantProposalReview, RequirementQuestion} from '../../types/assistant';
import type {DocumentView} from '../../types/document';
import {ProposalReview} from './ProposalReview';
import './assistant.css';

const requirements = {
  supply_voltage: {label: 'Supply voltage', example: 'Supply voltage is 400 V.'},
  incomer_rating: {label: 'Incomer rating', example: 'Incomer rating is 100 A.'},
  frequency: {label: 'Supply frequency', example: 'Supply frequency is 50 Hz.'},
  num_feeders: {label: 'Number of feeders', example: 'Number of feeders is 6.'},
};

type PreviewResult = AssistantProposalReview | RequirementQuestion;
type ReviewContext = {review: AssistantProposalReview; before: DocumentView | null; input?: string};

export function AssistantPanel({projectId}: {projectId: string}) {
  const project = useProjectStore();
  const commandBusy = useCommandStore(state => state.pending || !!state.proposal);
  const [requirement, setRequirement] = useState<keyof typeof requirements>('supply_voltage');
  const [text, setText] = useState('');
  const [proposalId, setProposalId] = useState('');
  const [context, setContext] = useState<ReviewContext | null>(null);
  const [question, setQuestion] = useState<RequirementQuestion | null>(null);
  const [action, setAction] = useState<'preview' | 'open' | 'apply' | 'reject' | null>(null);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [reviewConflict, setReviewConflict] = useState(false);
  const [retryApply, setRetryApply] = useState(false);
  const request = useRef<AbortController | null>(null);
  const deciding = useRef(false);

  useEffect(() => () => {request.current?.abort(); request.current = null;}, []);

  const load = async (mode: 'preview' | 'open', fetchResult: (signal: AbortSignal) => Promise<PreviewResult>, input?: string) => {
    if (request.current || deciding.current) return;
    const controller = new AbortController();
    const started = useProjectStore.getState();
    request.current = controller;
    setAction(mode); setError(''); setNotice('');
    try {
      const result = await fetchResult(controller.signal);
      if (request.current !== controller) return;
      if ('record' in result) {
        const current = useProjectStore.getState();
        const before = matchesAssistantBase(started, projectId, result) ? started.document
          : matchesAssistantBase(current, projectId, result) ? current.document : null;
        setContext({review: result, before, input}); setQuestion(null);
        setProposalId(result.record.proposal.proposal_id);
        if (result.decision?.status === 'APPLIED' && matchesAssistantBase(current, projectId, result)) {
          setNotice('Reopen the project to load the server’s applied draft.');
        }
      } else {
        setQuestion(result); setContext(null);
      }
      setReviewConflict(false); setRetryApply(false);
    } catch (failure) {
      if (request.current === controller) setError(failure instanceof Error ? failure.message : 'Could not load an assistant response.');
    } finally {
      if (request.current === controller) {request.current = null; setAction(null);}
    }
  };

  const cancel = () => {
    const pending = request.current;
    if (!pending) return;
    request.current = null;
    pending.abort();
    setAction(null); setNotice('Request cancelled.');
  };

  const decide = async (mode: 'apply' | 'reject') => {
    if (!context || context.review.decision || deciding.current || request.current) return;
    const {review} = context;
    if (mode === 'apply' && (applyBlocked || stale || (!retryApply && Date.now() >= Date.parse(review.record.expires_at)))) return;
    deciding.current = true;
    setAction(mode); setError(''); setNotice('');
    try {
      if (mode === 'apply') {
        const {approval, installed} = await useCommandStore.getState().applyAssistant(projectId, review);
        setContext({...context, review: {...review, decision: approval}});
        setRetryApply(false);
        if (!installed) setNotice('The server applied the proposal. Review your local edits and reopen the project to load the applied draft.');
      } else {
        const decision = await rejectAssistantProposal(projectId, review.record.proposal.proposal_id, review.review_sha256);
        setContext({...context, review: {...review, decision}});
        setRetryApply(false);
      }
    } catch (failure) {
      const status = failure instanceof ApiError ? failure.status : 0;
      const uncertain = mode === 'apply' && (status === 0 || status >= 500) &&
        !(failure instanceof ApiError && failure.code === 'ASSISTANT_APPLY_BLOCKED');
      if (mode === 'apply' || status === 409) setRetryApply(uncertain);
      if (status === 409 || status === 404 || (failure instanceof ApiError && failure.code === 'OPTIMIZATION_PREVIEW_CHANGED')) {
        setReviewConflict(true);
      }
      setError(uncertain ? 'Apply could not be confirmed. Retry Apply to check the same operation, or open the retained proposal to check its decision.'
        : failure instanceof Error ? failure.message : 'Could not record the proposal decision.');
    } finally {
      deciding.current = false;
      setAction(null);
    }
  };

  const review = context?.review;
  const stale = !!review && !matchesAssistantBase(project, projectId, review);
  const applyBlocked = !review || review.decision ? null
    : reviewConflict ? 'Open the retained proposal to check its decision, or create a new preview.'
    : commandBusy ? 'Finish the current engineering command before applying.' : recomputeAvailability(project).reason;
  const canPreview = !!project.document && !project.viewedRevisionId && !project.isLoadingProject;
  const preview = (event: FormEvent) => {
    event.preventDefault();
    if (canPreview && text.trim()) void load('preview', signal => previewAssistantRequirement(projectId,
      {requirement_id: requirement, text}, signal), text);
  };
  const open = (event: FormEvent) => {
    event.preventDefault();
    if (proposalId.trim()) void load('open', signal => fetchAssistantProposal(projectId, proposalId.trim(), signal));
  };

  return <div className="assistant-panel">
    <p>Preview a numeric requirement on PanelFlow’s local backend, or review a retained proposal by ID.</p>
    <details>
      <summary>Capabilities and data use</summary>
      <p>Numeric extraction uses the saved working draft. The audit record keeps the proposed value, cited character ranges and an input digest. External chat is unavailable here.</p>
      <p>Apply records your decision and updates the working draft. Recompute and publication are separate actions.</p>
    </details>
    {action && <div className="assistant-actions">
      <span role="status">{{preview: 'Preparing preview…', open: 'Opening proposal…', apply: 'Applying proposal…', reject: 'Rejecting proposal…'}[action]}</span>
      {(action === 'preview' || action === 'open') && <button type="button" className="editor-tool" onClick={cancel}>Cancel request</button>}
    </div>}
    {error && <p role="alert" className="console-row error">{error}</p>}
    {notice && <p role="status">{notice}</p>}
    {question && <section aria-label="Requirement question">
      <h3>Requirement question</h3>
      <p>{question.question}</p>
      <p><code>{question.requirement_id}</code> · {question.reason.replace(/_/g, ' ')} · Expected unit {question.expected_unit}</p>
    </section>}
    {context && <ProposalReview key={context.review.review_sha256} review={context.review} before={context.before} input={context.input}
      stale={stale} applyBlocked={applyBlocked} pending={!!action} retryApply={retryApply}
      onApply={() => void decide('apply')} onReject={() => void decide('reject')}/>}
    <form className="assistant-actions" onSubmit={preview}>
      <label>Requirement<select value={requirement} onChange={event => setRequirement(event.target.value as keyof typeof requirements)}>
        {Object.entries(requirements).map(([id, item]) => <option key={id} value={id}>{item.label}</option>)}
      </select></label>
      <label className="assistant-text">Requirement text<textarea value={text} onChange={event => setText(event.target.value)}
        placeholder={requirements[requirement].example} rows={2} maxLength={4000}/></label>
      <button type="submit" className="editor-tool" disabled={!canPreview || !text.trim() || !!action}>Preview requirement</button>
      {!canPreview && <span>Open a working draft to preview a requirement.</span>}
    </form>
    <form className="assistant-actions" onSubmit={open}>
      <label className="assistant-text">Retained proposal ID<input value={proposalId} onChange={event => setProposalId(event.target.value)} maxLength={128}/></label>
      <button type="submit" className="editor-tool" disabled={!proposalId.trim() || !!action}>Open retained proposal</button>
    </form>
  </div>;
}
