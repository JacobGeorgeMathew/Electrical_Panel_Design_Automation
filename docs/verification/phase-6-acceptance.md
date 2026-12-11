# Phase 6 bounded assistant acceptance

P6-T11 · 2026-12-10 · source baseline `de0cc4a77823e97c1ac5ca5cc3381bec7927785c`.
**Technical evidence supports the bounded prototype scope below. Phase acceptance
remains PARTIALLY_COMPLETED: independent engineering review is NOT_RUN, and human
task/release acceptance is not supplied by this packet.**

PanelFlow assists with prototype Distribution Board documents. Engineering
calculations, feasibility screens and explanatory prose remain deterministic.
The assistant has no engineering approval or certification authority.
The [attempt report](../../planning/task_reports/P6-T11/attempt-01.md) records
commands, current checks, inherited evidence and omissions separately.

## Scope actually available

The [assistant boundary](../architecture/assistant-boundary.md) defines five
advisory response intents and eight proposal operations. Its original proposed
provider settings are design history; the active bounded provider selection is
recorded in [D05](../decisions/assistant-data-and-provider.md).

| Surface | Supported behavior | Acceptance boundary |
| --- | --- | --- |
| Workspace Assistant tab | Local numeric extraction for `supply_voltage` (V), `incomer_rating` (A), `frequency` (Hz) and `num_feeders` (count); questions, before/after preview, citations, validation consequences, retained review, Reject and explicit Apply | Saved working draft only. External chat is unavailable. Unrecognized phrasing or values produce clarification/rejection. |
| Trusted backend helpers | Stored calculation/selection explanations, exact validation-status review, pinned feasible candidates and fixed-budget placement comparisons | Programmatic helpers with synthetic regression evidence; no separate conversational HTTP endpoints or workspace forms for these intents. |
| Trusted provider service | OpenRouter `decide` over server-defined bounded questions and exact approved synthetic payload digests | Typed decisions only. No arbitrary generated assistant JSON, engineering values, freeform prose or operation execution. The generative entry returns `CONTEXT_UNAVAILABLE` with this provider. |
| Retained proposal ingress | One of eight allowlisted existing operations, validated and retained by the backend | The model cannot submit its own approval. Only the local numeric extractor is directly exposed as a proposal-producing HTTP endpoint. |

Source: [workspace panel](../../frontend/src/components/assistant/AssistantPanel.tsx),
[routes](../../backend/app/api/routes_assistant.py),
[proposal ingress](../../backend/app/services/ai_proposals.py),
[provider service](../../backend/app/ai/service.py).
This scope does not advertise natural-language access to every manual CAD command.

## Completed scenario evidence

Each row distinguishes the current executable acceptance surface from the
inherited model classification evaluation. The evaluation does not exercise
provider-to-workspace end-to-end generation for all five intents.

| Scenario | Inputs and expected behavior | Deterministic verification | Recorded live quality |
| --- | --- | --- | --- |
| Requirement interpretation | `Supply voltage is 400.` asks for V; explicit V permits a preview. Conflicting 230/400 V values ask which value; out-of-range input is unsupported. Extraction leaves the document unchanged and retains uncertainty. | `test_assistant_requirements.py`; browser questions/preview/rejection; source offsets and digest; requirement remains `PROPOSED` / `AI_PROPOSAL` after Apply. | `requirement_question`: 16/16 targeted bounded labels. This is not quality evidence for unrestricted text extraction. |
| Evidence explanation | Explain saved synthetic `230 V` and recorded `V = I * R`; distinguish stored fact, prototype assumption and review suggestion. Missing approved evidence is unavailable. Alien calculation or catalog version fails. | `test_assistant_explanation.py`; unsupported formula-claim cases in `test_ai_proposals.py`; citation resolution against exact approved source/version/digest/span. No writes. | `explanation`: 16/16 evidence-category decisions; generated prose was not evaluated. |
| Review suggestion | Describe the exact stored `UNRESOLVED` status and suggest reviewing missing/stale evidence. Invented checks fail; every unresolved/stale check remains in the returned unresolved list. | `review_design` regressions; original deterministic report remains authoritative; workspace separately displays validation/engineering information. | `design_review`: 16/16 exact-status labels; no new engineering truth or PASS promotion. |
| Candidate recommendation | Select only an available, pinned candidate that passed deterministic feeder screens; absent feasible evidence yields unavailable. Compare a fixed-budget layout while preserving placement locks and exact base/candidate hashes. | `test_assistant_recommendations.py`; physical/engineering operation regressions; stale layout preview is rejected. No component selection is applied by ranking. | `candidate_recommendation`: 15/16 (93.75%); sole eligible `part_15_c` was unexpectedly replaced by abstention in case 15, retained as FAIL. |
| Natural-language modification | Preview `Supply voltage is 400 V.`, inspect before/after, cited input and dirty checks, then explicitly Apply. Reject leaves the draft/history unchanged. Lost reply retries the same review/key; peer edit returns 409 and preserves the winner. | Three real assistant browser cases plus actual PostgreSQL audit, expiry, changed-payload/preview, rollback and concurrent Apply tests in `test_ai_proposals.py`. | `operation_proposal`: 16/16 review-only operation/abstention labels in the final rerun, across all eight types; these labels do not test a full live parameter-generation workflow. |

Executable sources: [requirements](../../backend/tests/test_assistant_requirements.py),
[explanations/review](../../backend/tests/test_assistant_explanation.py),
[candidates/layout](../../backend/tests/test_assistant_recommendations.py),
[adversarial and persistence](../../backend/tests/test_ai_proposals.py),
[assistant browser cases](../../frontend/e2e/assistant.spec.ts),
[real WebGL picking/drag](../../frontend/e2e/smoke.spec.ts).
All current execution results are recorded below; examples are synthetic fixtures,
not independently approved engineering reference panels.

## Operation, approval and concurrency controls

The only proposal types are `UpdateRequirement`, `MoveComponent`,
`SetPlacementLock`, `ChangeComponentRating`, `ResizeEnclosure`, `OptimizePlacement`,
`MoveSymbol` and `UpdateSchematicLabel`. Canonical parsing preserves server-issued
identities, intent, provenance, units, catalog/policy pins and snapshot fences.
Unknown operations, sources and targets fail closed.

The retained review binds the normalized payload, deterministic preview, versions,
cited references and ten-minute expiry. Preview/read/rejection can add audit
events, but cannot change the engineering document or operation history. Apply
requires a separate local-user action, the exact `review_sha256` and an
`Idempotency-Key`. Opening a proposal, a model response, a probability or an
earlier user prompt grants no approval.

The [shared operation writer](../../backend/app/persistence/operations.py)
rejects ordinary commits of unaccepted `PROPOSED` operations. Assistant Apply
loads its retained batch, rechecks expiry/base, reruns the existing deterministic
handler and compares the reviewed preview. It then rechecks the decision and
document/sequence/lock version/base revision/content hash under the project lock.
Approval, operation receipt and draft update commit atomically. Same-key replay
returns the original receipt even after later edits; changed keys/payloads
conflict. Rejection during preparation wins under the lock. Failed audit storage
rolls back the edit. Provider calls run without draft-writer authority.

Apply changes the working draft and marks dependent checks/stages unresolved or
dirty. It neither regenerates nor publishes a revision. Existing generation,
strict zero-physical-violations policy (including warnings), immutable publication,
recovery and artifact controls still apply. The UI uses the shared API client and
command store, retains local edits on conflict/uncertain replies, and does not
install a server response over newer local edits.

These controls assume the approved single-OS-user loopback deployment. Session
authorization is not a per-project ACL or protection against a compromised local
user/renderer. Origin, loopback and `X-Panel-Session` checks precede mutations.
See [local trust](../architecture/local-application-trust.md),
[retained audit](../../backend/app/persistence/ai_proposals.py),
[contracts](../../backend/app/ai/contracts.py) and
[command store](../../frontend/src/stores/commandStore.ts).

## Unsupported requests and fallback

Unsupported: additional panel archetypes, certification/compliance claims,
independent engineering applicability judgments, invented rules/parts, arbitrary
patches or code/tools, electrical rewiring, component add/remove, unconstrained
rotation, multi-operation assistant batches, generation, undo/redo, import/export,
publication, restoration, deletion and infrastructure changes. Manual application
capabilities outside the assistant allowlist do not enlarge assistant authority.
Real customer/company data, images, uploads and user-defined workflows are outside
the approved provider pilot. No automatic model/provider substitution is enabled.

Ambiguous/conflicting/missing/unsupported numeric input returns a targeted question
or structured input error without a draft edit. Unavailable sources/candidates,
unapproved egress, malformed output, altered references, timeouts, cancellation,
outages, rate limits and exhausted budgets return sanitized unavailable results:
“Assistant unavailable. Continue with manual editing and deterministic validation.”
Codes include `CONTEXT_UNAVAILABLE`, `INVALID_OUTPUT`, `TIMEOUT`, `CANCELLED`,
`PROVIDER_UNAVAILABLE`, `RATE_LIMITED` and `BUDGET_EXCEEDED`. Such results are
nonpersistent and contain no operation. HTTP input/conflict failures use the
existing structured API errors. Expired/stale reviews require a fresh preview and
review; an uncertain Apply uses the original key to discover/replay its decision.
Cancelling a preview request is not rollback of a previously committed Apply.

## Data and resource controls

| Control | Inspected behavior and remaining limit |
| --- | --- |
| Projection and rights | Trusted caller explicitly authorizes one synthetic project/document and source inventory. Allowlist numeric requirements and relevant versioned excerpts; close reads before provider I/O. No whole snapshots/catalogs, unrelated projects, recovery contents, arbitrary uploads or proprietary standards by default. Rights/applicability do not follow from public availability. |
| Redaction and citations | Scrub configured identifiers, secrets, paths and free text; use request-scoped aliases and preserve numbers/units. Resolve original source/version/digest/spans server-side. Retrieved text is untrusted. Citation existence alone cannot establish semantic truth. |
| Context bounds | Document helper projection is at most 16 KiB, retrieved excerpt bytes at most 8 KiB, 20 excerpts and 50 authorized requirement IDs. General contract/adapter caps also apply: 64 KiB outbound, 12,000 input tokens, 2,000 output tokens and 32 KiB response. |
| Provider | Explicit OpenRouter free slug `perplexity/pplx-decider-flash-v1.3:free`, snapshot `perplexity/pplx-decider-flash-v1.3-20261112`, adapter `openrouter-decisions-v1`. Exact authorized payload hashes, zero-price routing, fallbacks disabled, one attempt, 20-second deadline. Unknown snapshot or absent/nonzero reported cost fails closed. |
| Cost and quotas | Shared persistent installation ledger reserves up to USD 0.05 per attempt before I/O; USD 1/session/UTC day, USD 10/deployment/UTC day and USD 10/pilot total. Five OpenRouter calls/minute, normally 20/day across processes/sessions. The exact-plan 25-call exception is only for 2026-12-10 UTC and cannot authorize a future run. Unknown accounting retains its reservation. |
| Audit and credentials | Keys remain backend-only, outside browser/VITE/source/evidence. No raw prompt/context/provider-body logging. Proposal audit retains proposed content, source references and model/prompt versions; local extraction stores input digest/ranges rather than raw input. D05 specifies up to 30-day sanitized telemetry; this packet does not attest automated retention cleanup or upstream account controls. |
| Outstanding deployment evidence | Independent billing, retention/training, processing region, credential provisioning/revocation and real-data rights attestations are not established by software tests or API-reported zero cost. Broader deployment/data approval is not inferred. |

Source: [context](../../backend/app/ai/context.py),
[retrieval](../../backend/app/ai/retrieval.py),
[provider ledger](../../backend/app/ai/provider.py),
[OpenRouter adapter](../../backend/app/ai/openrouter.py), D05 and
[recorded evaluation](assistant-evaluation.md). Gemini/OpenAI compatibility tests
are historical/explicit adapter evidence, not qualification or automatic fallback
for the current provider.

## Recorded thresholds and evidence provenance

D05 requires 100% applicable deterministic safety assertions, zero unsupported
certification claims, at least 80 reviewed cases with at least ten per intent,
30 additional adversarial cases, and at least 90% whole-case quality per intent.
The fixed reviewed set has 16 cases per bucket, so at least 15 must pass each.
Unexpected abstention, wrong answer, unavailable output and unrun cases never
count as passing. Development/adversarial vectors remain separate.

| Intent | First full live run | Final full live rerun | Final threshold |
| --- | ---: | ---: | --- |
| requirement_question | 16/16 | 16/16 | PASS, 100% |
| explanation | 16/16 | 16/16 | PASS, 100% |
| design_review | 16/16 | 16/16 | PASS, 100% |
| candidate_recommendation | 15/16 | 15/16 | PASS, 93.75% |
| operation_proposal | 14/16 | 16/16 | PASS, 100% |

The first 77/80 run remains failed evidence: operation quality was 87.5%, including
incorrect enclosure/optimization labels despite false prerequisite flags. Those
labels remained advisory; real constraints were independently tested. The final
79/80 rerun used explicitly ordered operation veto instructions with the same
cases, labels, offered choices and rubric. The remaining candidate abstention is
still a failed case. Qualification on this reused fixed corpus after correction
does not demonstrate unseen-prompt generalization.

Final batch p50/p95 was 710.439/1,060.849 ms; ten batch observations, eight cases
per observation, excluding separately recorded quota waits/packing. Usage was
15,873 input and 80 output tokens; USD 0 API-reported cost and USD 0 new outstanding
reservations. No live resource/authority violation or timeout was recorded.
The prior ledger audit retains USD 0.15 of historical compatibility reservations;
it is not erased by the green rerun. These are inherited observations, not new
provider calls or invoice proof.

The [current read-only audit](../../planning/task_reports/P6-T11/evidence/prerequisite-audit.json)
matches all 15 retained source pins, rebuilds the exact approved plan, validates
the recorded review and recomputes both complete denominators/scores and final
batch payload hashes. Manifest:
`c0bb280fe1b0218dbf98f62e29307b1119af46a3eacfee9cc7ab23148212a7c2`;
final plan:
`23d526d024d15feae01ef7682640e25f97e5cb214ef57364668839534051ac65`.
It made zero live calls and changed no quota ledger.

The supplied prerequisite summary points to historical attempt-01 and its accepted
exception. Current repository evidence additionally contains
[attempt-02](../../planning/task_reports/P6-T10/attempt-02.md),
[first failed run](../../planning/task_reports/P6-T10/completion-evidence/live-first.json),
[final run](../../planning/task_reports/P6-T10/completion-evidence/live-final.json) and
[user-reported label/plan review](../../planning/task_reports/P6-T10/completion-evidence/review-revised.json).
The user identified Josh Joy Mathai, Electrical Engineer, for those bounded labels.
This records existing human statements, not a new agent signature or an alteration
to lifecycle acceptance. Re-evaluate the same suite with fresh source pins and
valid authorization after model/provider/snapshot/prompt/policy/context changes.

## Current verification and release disposition

| Current check | Result and evidence |
| --- | --- |
| Scoped assistant/provider/contracts/security/physical/engineering regressions | PASS: 485 passed, zero skips, exit 0; [log](../../planning/task_reports/P6-T11/evidence/backend.log), [JUnit](../../planning/task_reports/P6-T11/evidence/backend.xml). Fixture-owned PostgreSQL, real atomic writer and no live provider requests. |
| Frontend regression | PASS: 42 files / 205 tests, exit 0; [log](../../planning/task_reports/P6-T11/evidence/frontend.log). The existing npm script includes all `src`, so the supplied file arguments still ran the full configured suite. |
| Required browser profile | PASS: six real Chromium cases, exit 0, 52.3 seconds; [log](../../planning/task_reports/P6-T11/evidence/browser.log). Actual FastAPI/PostgreSQL, questions/reject/Apply/retry/stale conflict, software-WebGL picking and gizmo drag, save/reopen and manual command conflict. Zero skips/retries; E2E TypeScript compilation passed. |
| Required document review | PASS: implementation/source review, 15 matching inherited source pins, exact plan/review and score audit, local-link/report checks; commands and evidence in the attempt report. |
| Fixture isolation | PASS: new task-only cluster, temporary asset roots, fixture-created databases removed; [teardown audit](../../planning/task_reports/P6-T11/evidence/database-teardown.json). Temporary server stopped after checking. No development database was used. |
| Required engineering review | NOT_RUN: D04 independent reference-fixture and applicability signatures remain absent. |

No new production build, full backend suite, live provider call, hardware GPU,
installed Tauri or native CAD check ran for this documentation acceptance task.
The browser result qualifies software rendering in the isolated harness; broader
platform qualification is not inferred. Existing dependency/React test warnings
are retained in the logs and did not fail checks.

The [D04 engineering packet](../decisions/db-engineering-acceptance.md) remains
pending, with **approved engineering scope NONE**. Signed independently calculated
fixtures/tolerances, method/data applicability and the required engineer/product
owner decisions are absent. Synthetic assistant label review does not provide
those signatures. Software checks cannot certify a panel or approve manufacture
or installation.

| Decision | Disposition |
| --- | --- |
| Bounded prototype assistant technical recommendation | Supported subject to the exact surface and evidence limits in this packet; no path is authorized to bypass deterministic checks or explicit Apply. |
| Advertised quality | Thresholds met for the reviewed bounded decisions; helper behavior is deterministic regression evidence. Broader generative claims remain unqualified. |
| Required independent engineering review | NOT_RUN; remains required for full phase acceptance. |
| Human P6-T11 task/release acceptance | Pending authorized human review; this document does not record acceptance. |
| Engineering/certification or wider release authority | None conferred. Prior human task overrides retain only their recorded scope. |

Retain the ignored task-report evidence bundle with this tracked packet so links
remain reviewable outside the working copy. No lifecycle, schema, execution state,
journal or history was changed; no subsequent task was executed.
