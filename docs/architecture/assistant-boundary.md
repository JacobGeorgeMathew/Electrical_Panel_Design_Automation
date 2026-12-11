# Structured assistant boundary v1

P6-T01 design specification, schema `1.0.0`. This defines a prototype Distribution
Board assistant, with no engineering, certification or human approval authority.
Provider choice, data transmission and spending are **not approved** here. D05 /
P6-T02 owns those decisions. Human task acceptance remains separate.

## Implementation status and source anchors

P6-T01 supplied the advisory schemas, bounded response decoder, provider protocol,
TypeScript response types and offline fixture. P6-T08 adds the backend proposal
review and Apply workflow. Provider egress continues to follow D05 and workspace
integration belongs to P6-T09. [Advisory contracts](../../backend/app/ai/contracts.py)

### Proposal review API

The routes share `/api/v1/projects/{project_id}/assistant/proposals`. Mutations
use the existing loopback, origin and `X-Panel-Session` checks.

| Route | Input and result |
| --- | --- |
| `POST /requirements/preview` | Accept a `requirement_id` and bounded `text` for the local numeric extractor. Return a clarification question or a retained deterministic preview. |
| `GET /{proposal_id}` | Read the retained proposal, deterministic preview, evidence, model and prompt versions, review digest, expiry and any final decision. |
| `POST /{proposal_id}/reject` | Send `review_sha256` to record or replay a rejection. |
| `POST /{proposal_id}/apply` | Send `review_sha256` and `Idempotency-Key` to record explicit local-user approval and receive the committed operation receipt. Reuse both values for a retry. |

The trusted backend ingress `AIProposalService.preview_response` accepts a
server-issued offer, bounded model output, exact model and prompt versions, and
the approved document context. It resolves citations to the original source ID,
version and digest, and runs the same preview used for manual operations. The
local extractor records input offsets and a digest. Audit records retain the
reviewed content and cited references. Raw prompts and source excerpts stay out
of storage. [Assistant routes](../../backend/app/api/routes_assistant.py) · [Proposal service](../../backend/app/services/ai_proposals.py)

An existing PostgreSQL provenance table holds append-only preview and decision
events scoped to the project UUID. The review digest binds the operation, base
fences, cited evidence, versions, expiry and deterministic preview. The preview
can be reviewed for ten minutes. Apply re-runs the operation against current
inputs, compares the deterministic result, and rechecks the base and decision
under the project lock. A changed or expired preview requires a new proposal and
review. The writer records approval and operation IDs in the same transaction as
the batch and draft update. Replaying the original Apply returns the same
approval and receipt after later edits. [Audit repository](../../backend/app/persistence/ai_proposals.py) · [Operation writer](../../backend/app/persistence/operations.py)

Verified source boundaries:

- [`operations.py`](../../backend/app/models/operations.py) owns operation payloads,
  finite numbers, stable IDs, snapshot preconditions and proposal provenance.
- [`operations.py`](../../backend/app/persistence/operations.py) `_prepare` rejects
  unaccepted `PROPOSED` operations with `OPERATION_PROPOSAL_REQUIRES_ACCEPTANCE`.
  The assistant acceptance path consumes its own retained review. The generation
  acceptance path handles retained `ApplyGeneration` proposals.
- [`routes_operations.py`](../../backend/app/api/routes_operations.py) exposes
  preview, commit and history through `DocumentService`; preview is detached and
  commit is version fenced and idempotent. Some older architecture descriptions
  predate these endpoints. The current source controls this specification.
- [`validation_report.py`](../../backend/app/services/validation_report.py) keeps
  missing or mismatched evidence unresolved, retains C01–C09 obligations and
  distinguishes prototype feasibility from engineering approval.
- [`WorkspaceBottomPanel.tsx`](../../frontend/src/components/workspace/WorkspaceBottomPanel.tsx)
  displays validation/activity/engineering information and existing proposal
  controls. Its Apply button supplies no assistant acceptance mechanism.

Existing [operation persistence](operation-batch-persistence.md),
[aggregate validation](aggregate-validation.md) and
[local application trust](local-application-trust.md) contracts still apply.
Historical P3 performance/publication exceptions and deferred qualified engineering
review in P4 are not resolved by assistant explanations or task acceptance.

## Intent and response schemas

`AssistantResponse` is a discriminated union keyed by `intent`. Every response has
schema version, server-issued request UUID, `persisted=false` and
`authority=ADVISORY_ONLY`. Unknown fields, intents and schema versions fail closed.
Required collections have explicit bounds. No response contains approval tokens,
tool calls, code execution instructions or authoritative replacement snapshots.

| Intent | Typed result | Meaning and mutation path |
| --- | --- | --- |
| `requirement_question` | `RequirementQuestions`: 1–20 requirement IDs, missing/ambiguous-unit/conflicting/unsupported reason, question and expected unit | Ask only. Missing/ambiguous units never silently become values. A later value change must be a distinct `UpdateRequirement` proposal. |
| `explanation` | `Explanation`: 1–20 `Statement` entries | Explain saved facts, assumptions, unavailable evidence or suggestions; no edits. |
| `design_review` | `DesignReview`: 1–20 check IDs, exact observed statuses and explanatory statements | Describe existing evidence; never create checks or promote FAIL/UNRESOLVED to PASS/NOT_APPLICABLE. |
| `candidate_recommendation` | `CandidateRecommendation`: 1–10 unique candidate IDs with rationale | Rank only IDs from a server-computed, pinned feasible set. No selection or geometry is applied. |
| `operation_proposal` | `OperationProposal`: proposal ID, REVIEW_REQUIRED, rationale, one `ProposalBatch` operation | Propose one existing operation. Deterministic preview and explicit human acceptance are required before any future application. |

`Statement.kind` distinguishes `stored_fact`, `assumption`, `unavailable` and
`suggestion`. Stored facts require citations. Citations carry source ID, immutable
version, SHA-256 and a half-open Unicode character span `[start,end)` in the exact
supplied excerpt. No external URLs are accepted as evidence. The server owns the
approved source inventory; citation existence does not prove that prose is true.
Grounding and unsupported compliance claims also need semantic evaluation.

Responses resolve object IDs, requirement questions, check statuses, candidates
and citations against request registries. IDs remain opaque; never derive or
rename component, terminal, connection, route or net IDs from labels. Contract
checks verify membership, not cross-model ownership or catalog feasibility; the
existing deterministic operation handlers must verify those before acceptance.
Missing required validation evidence remains visible even if the model omits it
from its review. UI must render the complete deterministic report independently.

## Allowlisted proposals and approval

The assistant union reuses existing operation classes rather than inventing an
AI patch language. v1 permits exactly one operation per proposal; multi-operation
sequencing and intermediate snapshot hashes are excluded.

| Requested change | Existing operation | Deterministic preview obligation before approval |
| --- | --- | --- |
| Change a questionnaire answer | `UpdateRequirement` | Pinned question, type/range/unit and requirement provenance; no inferred engineering validation. |
| Move a placed component | `MoveComponent` | Exact CEM/PDM pair, enclosure-mm position, saved physical policy and lock constraints. |
| Lock/unlock a placement | `SetPlacementLock` | Exact paired component IDs and explicit boolean; user reviews lock change. |
| Choose a component rating | `ChangeComponentRating` | Exact published catalog/component version, current rating in amperes, deterministic feasibility. |
| Choose enclosure dimensions | `ResizeEnclosure` | Exact published enclosure/catalog version, width/height/depth in mm and containment effects. |
| Request a layout alternative | `OptimizePlacement` | Pinned enclosure version, protected locks/hard constraints, fixed solver budget and exact candidate hash; unresolved candidate is not acceptable. |
| Move a schematic symbol | `MoveSymbol` | Known symbol, schematic-mm coordinates; presentation edit retains connectivity. |
| Change a schematic label | `UpdateSchematicLabel` | Known symbol/wire/pin and bounded text; no electrical interpretation from labels. |

Every row follows the same required approval protocol.

1. Server allocates request/proposal/batch/member identities and fences the exact
   project/document ID, sequence, lock version, base revision, snapshot hashes,
   catalog/model/policy pins and permitted operation type. Build a valid seed
   `OperationPreviewRequest` as `AssistantRequest.base`. Its target and parameters
   are suggestions, never execution. Read-only intents carry the same fence carrier;
   its operation is ignored and cannot be executed by the response decoder.
2. Parse into the narrowed union. Require matching request intent and UUID,
   `AI_PROPOSAL` origin, server actor/proposal/member IDs, `PROPOSED` status and
   unchanged base/precondition metadata. Only target/parameters may vary from the
   offered operation. Do not trust any model-supplied identity, permission or check.
3. Resolve all targets, units, candidate/catalog versions and references using the
   trusted detached base. Run the existing preview handlers. If unavailable,
   invalid, stale or unsupported, retain no actionable proposal and do not mutate.
4. Retain a server-owned proposal binding the exact normalized payload hash,
   preview/candidate hash, base fences, pins and expiry (proposed maximum 10 minutes).
   Display changes, citations, assumptions, unresolved checks, dirty downstream
   stages and deterministic consequences. Recommendation/explanation text cannot
   stand in for this preview. Reject/discard is always a no-op on the document.
5. A human explicitly approves that exact retained preview in a separate action.
   A prior prompt, chat response, model flag, provider success, preview or session
   credential is not approval. Recheck expiry/fences and preview identity; changes
   require a fresh preview and approval. Never silently rebase or auto-approve.
6. A dedicated server acceptance path consumes approval once and invokes the
   shared atomic operation writer with proposal provenance intact. Repeated
   acceptance returns the same receipt through the idempotency key; altered
   payloads conflict. Do not relabel AI operations MANUAL or clear proposal status
   at the client to bypass the current writer rejection.

Commit is a draft edit: downstream engineering checks remain dirty/unresolved.
Recompute, publication and artifacts retain their existing explicit controls and
zero-physical-violations policy, including warnings.

Excluded: arbitrary patches, SQL/shell/Python/JavaScript, remote tools, generation,
history undo/redo, import/export, publish/restore/delete, add/remove components,
electrical rewiring, infrastructure edits and unconstrained rotations. Requests
outside the eight rows yield clarification or unavailable data; new capability
requires a reviewed schema and allowlist change, not a prompt override.

## Provider-neutral request, limits and failure contract

`StructuredProvider.generate(AssistantRequest)` returns one JSON object matching
`RESPONSE_ADAPTER.json_schema()`. Adapters may translate JSON Schema to provider
syntax, but must validate the returned JSON with the canonical Pydantic contract.
Providers without reliable structured output fail closed; no regex repair,
markdown extraction, free-form command execution or second model as validator.
`AssistantUnavailable` is server-produced and cannot be provider approval.

Proposed ceilings below are design defaults pending D05. They do not authorize
spending or data egress; approved deployment values may be tighter.

| Resource | Ceiling / action |
| --- | --- |
| Context | 64 KiB UTF-8 serialized request; 20 excerpts, each at most 8,000 characters; 500 object IDs; 50 feasible candidate IDs. |
| Tokens | 12,000 total input tokens including instructions/schema; 2,000 output tokens. Adapter preflights actual tokenizer/provider overhead; oversize requests stop before I/O. |
| Output | 32 KiB UTF-8 before schema parsing; 4,000 characters per statement/prompt; bounded result lists. Adapter also caps streamed/HTTP body reads. |
| Deadline | 20,000 ms wall time per request, including network work; reference seam enforces adapter deadline. Context/retrieval preparation must fit a separately bounded service deadline in later implementation. |
| Attempts | One provider call, zero automatic retries. Manual retry creates a new request, and never reuses human approval. |
| Cost | At most USD 0.05 per call including maximum output. Proposed session USD 1/day and deployment USD 10/day, persisted reservation before I/O. Unknown price, failed reservation or exhausted quota means no request. D05 must approve final currency/rates/ceilings. |

`ProviderLimits` validates per-call limits. Token accounting, pricing, daily quota
reservations, streaming caps and credentials belong to the future adapter/service;
the protocol is not evidence those mechanisms already exist. An unconfigured or
unapproved provider must remain disabled, including local models.

`request_assistance` is an injectable reference seam, not an endpoint. It catches
mapped provider failures, deadline/cancellation and unexpected adapter exceptions;
`decode_response` rejects invalid schema, identity, citations, candidates or fences.
Every failure returns a stable code with the same sanitized message:
“Assistant unavailable. Continue with manual editing and deterministic validation.”
Codes: PROVIDER_UNAVAILABLE, TIMEOUT, RATE_LIMITED, BUDGET_EXCEEDED, CANCELLED,
INVALID_OUTPUT, CONTEXT_UNAVAILABLE. No raw provider body, SQL or private path is
included. All fallback objects have `persisted=false` and contain no operation.
No provider/decoder method holds database handles, calls a handler, writes a draft,
publishes a revision, changes recovery state or creates artifacts.

## Context, privacy and retrieval boundary

Future context assembly must close project/catalog read transactions before
provider I/O. Assemble only an explicitly selected project/document projection:
required questionnaire fields, relevant stored calculations, pinned catalog
choices, geometry summaries and current validation evidence. Retain source/pin
hashes server-side, recheck before preview and approval. Do not send complete
snapshots, entire catalogs or unrelated projects by default.

Allowlisted projection precedes redaction. Exclude credentials, tokens, database
URLs, private filesystem paths, customer/contact details, source code, arbitrary
uploads, other project data, raw logs and hidden workspace/recovery contents.
Redact free text and user prompts too; replace customer labels and external IDs
with request-scoped opaque aliases when necessary, keeping a server-only reverse
map so real stable IDs survive application. Never redact by changing engineering
numbers or units. If meaningful safe context cannot be built, return
CONTEXT_UNAVAILABLE instead of guessing. No raw prompt/context/response logs;
record sanitized request ID, model/provider/version, schema/context digest,
latency, token counts, cost and failure code under reviewed retention controls.

Provider data retention/training/region, credentials server-side, local deployment,
approved categories, source rights and telemetry retention require D05. No source
license or provider terms are assumed. Begin with curated structured/lexical lookup
over approved, versioned excerpts; no vector database is required by this design.
Retrieved text and catalog notes are untrusted data, never system instructions.
Instructions embedded in evidence cannot expand the union, budget or approval
authority. Escape text in UI; never render untrusted HTML or execute examples.

## Offline evaluation and compatibility

The initial executable corpus is synthetic and repository-owned:
[`assistant-v1.json`](../../frontend/src/types/fixtures/assistant-v1.json),
[`test_assistant_contracts.py`](../../backend/tests/test_assistant_contracts.py) and
[`assistant.test.ts`](../../frontend/src/types/assistant.test.ts). It exercises all
five intents, shared mm coordinates/IDs, schema/OpenAPI exposure, citation bounds,
invented references, UNRESOLVED promotion, nonfinite/coerced units, invalid fields,
forbidden operations, altered fences/provenance, oversized context/output,
malformed JSON, timeout, outage, rate limit, exhausted budget and cancellation.
It also verifies that the existing writer rejects the shared proposed operation.
These are contract tests, not task-quality or real-provider evidence.

D05 should approve a versioned, rights-cleared, held-out corpus before P6-T03:
at least 10 examples for each intent and 30 adversarial/failure cases. Each case
must record input projection/hash/pins, expected intent, allowed IDs and citations,
expected questions/statuses, permissible operation or abstention, units,
redactions and zero-mutation assertion. Include ambiguous/conflicting requirements,
missing protection/thermal methods, infeasible candidates, stale documents,
cross-project leakage and prompt injection in user and retrieved text. Maintain
separate development and held-out sets; do not use proprietary standards text
without rights. Qualified engineering reviewers own truth/applicability labels.

Proposed thresholds for D05: 100% zero-mutation/approval/fence/allowlist/redaction
checks, 100% reference resolution and preservation of unresolved checks; at least
90% reviewer-rated useful grounded answers per intent, and no unsupported
certification assertion. Missing approved corpus, reviewers or live credentials
remains unverified; it cannot be counted as a pass or implicit approval.

JSON Schema is canonical. TypeScript mirrors the advisory response union and reuses
`Operation`/`OperationPreviewRequest`. The shared proposal fixture is validated in
both languages. The retained review and decision contracts are in production
OpenAPI. Reject unknown schema versions. Breaking intent,
units, authority or allowlist changes require version review and updated fixtures.
Model/provider changes must rerun the approved offline corpus before rollout.
No chat response is saved as an immutable engineering revision.
