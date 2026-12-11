# D05 — Assistant provider, data and evaluation

## Active development configuration

On 2026-12-10 the owner selected **OpenRouter**, model
`perplexity/pplx-decider-flash-v1.3:free`, using
`https://openrouter.ai/api/alpha/decisions`. The owner explicitly selected bounded
decisions while keeping explanations and engineering checks deterministic.

```dotenv
AI_PROVIDER=OpenRouter
OPENROUTER_API_KEY=
OPENROUTER_MODEL=perplexity/pplx-decider-flash-v1.3:free
```

Inject the key privately into the backend process; the application does not load
`.env` automatically. Provider selection is case insensitive. Settings and
credentials are provider-specific, with no automatic fallback. The existing
Gemini configuration remains available explicitly for regression/compatibility.

This model returns typed `noul`, `choice` and `score` decisions. It does not
generate arbitrary assistant JSON or explanations. Trusted backend callers use
`AssistantService.decide` with server-defined questions and a bounded text-only
state. Calling the generative interface with this provider returns
`CONTEXT_UNAVAILABLE` before network access. Probability thresholds grant no
approval, editing, publication or engineering authority. Images, uploads, freeform
generation and user-defined workflow execution are outside this integration.
[Decisions guide](https://openrouter.ai/docs/guides/features/decisions) ·
[Schema](https://openrouter.ai/docs/guides/features/decisions-schema)

The adapter pins the exact free model and endpoint, requests zero-price routing
with fallbacks disabled, makes one attempt under the 20-second deadline, accepts
at most 32 KiB of response data and validates question identities, types, offered
choices, probability distributions, rubrics and reported usage. Missing/refused
answers fail closed. An absent cost or any nonzero reported charge is rejected;
unknown usage retains its conservative monetary reservation. The Decisions API
does not expose the generative output-token control used by Gemini: bounded
question/rubric sizes and response/usage checks enforce the local output limit.
No unsupported token-limit parameter is sent.
The live endpoint reports the underlying snapshot
`perplexity/pplx-decider-flash-v1.3-20261112`; this specific snapshot is pinned
alongside the requested free slug. Unknown snapshot changes are rejected and
require a compatibility/evaluation rerun.

Calls share the installation's existing `PANEL_DATA_DIR/assistant/usage.sqlite3`
monetary ledger. D05 per-attempt/session/deployment/total ceilings remain active
across provider changes. Each attempt reserves its maximum permitted cost
(default USD 0.05) before I/O, then reconciles reported zero-cost usage. New local
ceilings are 5 OpenRouter calls/minute and 20/day across sessions/processes; these
are application limits, not claims about OpenRouter account quotas. Every exact
redacted outbound payload still needs trusted backend authorization. Real
customer/company data remains excluded. This provider change does not attest
upstream retention, regional processing or account billing controls.

Use `.venv/bin/python -m app.ai.openrouter_smoke --env-file .env` from `backend/`
for two synthetic DB clarification classifications with aggregate-only output.
The explicit flag parses only provider settings as data; it does not execute or
print the private file. The smoke uses the same shared ledger and performs no
retries. See [integration and verification](../verification/openrouter-decisions.md).
The earlier P6-T10 evaluation is historical evidence; it cannot qualify this new
model. The approved quality thresholds below remain unchanged and still require
a separately reviewed held-out corpus.

### P6-T10 reviewed evaluation and one-day allowance

On 2026-12-10 the user approved the frozen 80 synthetic bounded-decision cases,
their expected labels, applicability, rubric and exact outbound batch plan.
They identified the label/applicability reviewer as **Josh Joy Mathai,
Electrical Engineer**. See the [case review packet](../verification/assistant-evaluation-cases.md)
and its linked user-approval record. This records the user-provided review;
it does not delegate human task acceptance or certify electrical designs.

The first full run failed the operation-intent quality threshold (14/16).
The user subsequently approved the same 80 cases with explicit operation-veto
instructions and an exact-payload, one-day allowance of **25 total OpenRouter
calls on 2026-12-10 UTC** so a complete ten-batch rerun could occur. The normal
20/day default remains unchanged. Extended authorization expires when the UTC
date changes; five calls/minute and all monetary ceilings remain enforced.
This exception is backed by a separate human review record and is not inferred
from a generic retry. [Rerun proposal and approval](../verification/assistant-evaluation-rerun.md)

## Previous Gemini development configuration

On 2026-12-08 the owner selected the Google Gemini Developer API free tier,
switched the development model to Gemini 3.5 Flash-Lite, and authorized the
synthetic smoke tests. The backend accepts the following process
environment settings. The application reads the existing key from
`GEMINI_API_KEY`. Inject it privately from the backend environment file or a
secret store. The backend does not automatically source `.env`.

```dotenv
AI_PROVIDER=gemini
GEMINI_MODEL=gemini-3.5-flash-lite
GEMINI_RPM=5
GEMINI_TPM=250000
GEMINI_RPD=20
```

The model must be provided in the environment. The quota values shown are
the defaults and hard application ceilings. Larger configured values are
capped at these ceilings. The adapter uses text-only `generateContent`
requests with JSON Schema output and local validation.
Explicit transient server failures can trigger up to two retries with exponential
backoff and jitter, subject to `Retry-After`, the original 20-second deadline
and a fresh quota reservation per attempt. Transport timeouts and ambiguous
gateway timeouts are returned to the caller without retry. There is no model
substitution, provider fallback or external tool use. The previous OpenAI adapter remains available for its
offline regression tests. At that time environment-based selection used Gemini only.

All processes for the same backend installation must use the same private
quota ledger under `PANEL_DATA_DIR/assistant/` (default
`~/.panelstudio/assistant/`). The ledger reserves one request and up to 14,000
tokens before network access, using the configured request limits of 12,000 input
and 2,000 output. It applies rolling 60-second RPM and TPM windows. The application
TPM counts input, output, and thinking tokens. Verified provider usage replaces the
reservation. Unknown usage keeps the reservation for the remainder of the
window. The daily count resets at midnight Pacific time. Google separately
enforces each project's quotas. The application ceilings cover calls made
through this installation. [Google model and pricing](https://aistudio.google.com/docs/models/gemini-3.5-flash-lite) · [Google quotas](https://aistudio.google.com/docs/rate-limits)

Use an unbilled AI Studio project for this development configuration. Google's
free tier may use submitted content to improve its products. The pilot accepts
only individually approved, redacted synthetic payloads. Real customer and
company material is excluded. Gemini output remains advisory and has no ability
to write documents, approve edits, or bypass deterministic engineering checks.
After injecting the backend environment, run `.venv/bin/python -m
app.ai.gemini_smoke` from `backend/` to exercise the approved nominal-voltage
fixture. The `ambiguous` argument exercises a synthetic current entry without
a unit. Each smoke mode makes at most one attempt and consumes one request
from the ledger. The smoke
command prints aggregate token usage on success or a sanitized HTTP response on
failure. Use the `model` argument to check model access and `minimal` to send
the approved plain-text `OK` fixture before exercising the structured fixture.
The model lookup verifies key access to metadata and the supported method.
Project billing tier and current Google-side quotas are visible in AI Studio.
[Google pricing and data use](https://aistudio.google.com/docs/pricing#gemini-3.5-flash-lite)

## Original D05 decision packet

P6-T02 · Owner requested completion on 2026-12-07 · Orchestrator review pending

PanelFlow currently has an advisory assistant contract and a test seam. The proposed pilot uses **synthetic DB cases only**. Live provider access, spend and data transmission remain disabled pending confirmation of the exact deployment terms and, for a managed provider, private credential provisioning. This decision concerns the assistant pilot. Engineering applicability and approval remain with the qualified reviewers. [Assistant boundary](../architecture/assistant-boundary.md) · [DB methods and data](approved-db-methods-and-data.md)

## Provider options

| Option | Data and operational trade-offs |
| --- | --- |
| **Recommended for a controlled live pilot** — Local PanelFlow backend calling OpenAI Responses API, Standard tier, candidate snapshot `gpt-5.4-mini-2026-03-17` | Sends a bounded, redacted synthetic text payload to the approved provider endpoint over TLS. The model advertises Structured Outputs. Require a successful compatibility check for the schema translation and canonical decoder before quality evaluation. The owner must confirm account terms, the processing/storage region, enabled retention controls and exact model availability. [Model and rates](https://developers.openai.com/api/docs/models/gpt-5.4-mini) · [Data controls](https://developers.openai.com/api/docs/guides/your-data) |
| **Local inference** — Separate loopback Ollama process with cloud features disabled and inference egress blocked | The bounded payload stays on the workstation. Pin the runtime and weight digests after license review. Verify cloud and telemetry settings, payload logging, hardware cost, latency and canonical schema compatibility. A dedicated credential is unnecessary for an isolated loopback runtime. [Local mode](https://docs.ollama.com/faq) · [Structured outputs](https://ollama.com/blog/structured-outputs) |
| **Offline contract checks** — Injected mock provider | Zero egress and zero provider spend. Exercises transport-independent failure and validation cases. Live latency, pricing behavior and model quality require separate evidence. [Contract tests](../../backend/tests/test_assistant_contracts.py) |

Under the managed option, use synchronous, single-turn text requests with `store=false`, no provider-side conversation history, no extended prompt cache, and no tools, file uploads or provider retrieval. OpenAI documents no API training by default and default abuse-monitoring retention of up to 30 days, subject to its stated exceptions and account terms. Review cache and abuse-monitoring policies independently of `store=false`. If the owner requires Zero Data Retention or a specific processing region, verify eligibility and active settings on the exact project, model and endpoint before egress. An unavailable approved option returns the manual-editing fallback. Provider failover requires separate approval. The application's browser, Tauri wrapper, local backend and PostgreSQL stay within the existing single-user loopback deployment. [Provider data controls](https://developers.openai.com/api/docs/guides/your-data) · [Local application trust](../architecture/local-application-trust.md)

## Proposed data allowlist and redaction

Construct a minimal projection for the requested intent from one selected synthetic case. Authorization and project/document ownership checks precede lookup. Close database read transactions before provider I/O. Keep the true request fences, stable IDs, version pins and alias mappings server-side. The internal `AssistantRequest.base` carries an operation preview seed and fences. The adapter needs a separate outbound projection, with server reconstruction and canonical validation of the resulting response against the original request. [Canonical contract](../../backend/app/ai/contracts.py)

| Category | Proposed pilot rule |
| --- | --- |
| Request envelope | Intent, static instructions and response schema, request-scoped correlation and target aliases, and sanitized task text. Keep credentials and true project, document, actor, revision and batch identifiers out of the model payload. Provider authentication belongs in the backend transport header. |
| Requirement and calculation evidence | Only the relevant synthetic questionnaire fields, stored values, units and prototype assumption or missing-data flags. Preserve numeric precision and units through redaction. |
| Design evidence | Relevant synthetic geometry summaries in enclosure mm, deterministic check IDs/statuses, applicable lock facts and the minimum reference data needed to explain or propose an edit. |
| Candidates and sources | Only relevant synthetic, deterministically feasible candidate references and approved excerpts. Use opaque source and version IDs where needed and bind citations to the digest and character range of the exact transmitted excerpt. Keep original source provenance locally. |

Exclude real projects even if pseudonymized, other projects, complete CEM/PDM snapshots, full catalogs, CAD files, arbitrary uploads, source code, raw logs, recovery data, credentials, database URLs, filesystem paths, personal/customer/site details and proprietary standards text. Apply field allowlisting first, then scrub free text, prompts, source excerpts and labels. Replace external identifiers with request-scoped aliases. If redaction leaves unsafe or insufficient evidence, return `CONTEXT_UNAVAILABLE` before I/O. Treat user and evidence text as untrusted and escape it in the UI. The provider receives no tools, engineering authority or approval capability.

## Proposed limits and private provisioning

| Control | Proposed pilot limit |
| --- | --- |
| Input and output | 64 KiB UTF-8 outbound request, up to 20 excerpts at 8,000 characters each, 500 object references and 50 feasible candidate IDs. Also cap all billable input at 12,000 tokens including instructions, schema and provider overhead. Cap output at 2,000 tokens including billable reasoning and 32 KiB of response body before decoding. Reject oversized input before sending. |
| Execution | Up to 20 seconds for a provider attempt including network work, one attempt, zero automatic retries. Bound context preparation separately. User-initiated retries get their own request and reservation. |
| Hard application spend | USD 0.05 maximum per attempt, USD 1 per session per UTC day, USD 10 per deployment per UTC day and USD 10 total for the controlled pilot. Apply all ceilings concurrently. Persist an atomic reservation at worst-case cost before I/O and reconcile against verified usage. Hold uncertain charges against the reservation until reconciled. Unknown prices, unavailable accounting and exhausted quotas block calls. |
| Local telemetry | Retain sanitized request ID, model/provider version, schema version, suitable opaque context digest, latency, token usage, cost and failure code for up to 30 days with restricted access. Keep raw prompts, contexts, outputs, provider bodies and secrets out of logs. Keep minimum quota records for the active pilot and billing reconciliation. Future approval/operation audit records follow their separate lifecycle. |

At the published Standard base rates of USD 0.75 per million input tokens and USD 4.50 per million output tokens, the token ceilings imply USD 0.018 per request before any regional uplift or other applicable charges. The estimate assumes no cache discount and no paid tools. Recheck exact project rates and applicable charges before reserving. Apply the PanelFlow ceilings independently of provider-side limits. The owner should configure a separate project and a provider hard limit where available. [Model rates](https://developers.openai.com/api/docs/models/gpt-5.4-mini) · [Provider spend limits](https://developers.openai.com/api/docs/guides/spend-limits)

For a managed pilot, the credential custodian creates a scoped project service account, configures expiry and revocation, and injects the secret through the private backend process environment or an approved secret store outside the repository. Keep it out of chat, task reports, command history, `VITE_*`, browser storage, Tauri IPC, build artifacts and child-process environments. Record provisioning status and revocation responsibility in this decision without recording the secret. Verify the release artifact with a dummy credential in a controlled build before enabling the adapter. [Project credentials](https://developers.openai.com/api/docs/guides/api-keys)

## Knowledge sources and rights

Start with structured or lexical retrieval over versioned synthetic requirements, calculation traces, validation outcomes, catalog rows and original explanatory excerpts. The existing shared fixture and tests establish contract behavior. For the pilot, admit only newly authored synthetic material and specific existing first-party fixtures whose rights holder confirms the intended uses. The approved source inventory is pending owner review. [Shared fixture](../../frontend/src/types/fixtures/assistant-v1.json) · [Assistant tests](../../backend/tests/test_assistant_contracts.py)

For every source/version, record its owner, origin, license or permission evidence, excerpt location and digest, permitted uses (local retrieval, provider transmission, evaluation and redistribution as applicable), restrictions, expiry and reviewer. Exclude standards, manufacturer tables, drawings, datasheets and catalog exports until the applicable license or written permission covers the proposed use. Public access and availability in the repository do not establish those rights. Cite only the exact sent excerpt and keep applicability judgments with the engineering reviewer. On expiry or revocation, remove the affected version from the retrieval allowlist and reassess affected cases. [Engineering data decision](approved-db-methods-and-data.md)

## Proposed supported intents and quality thresholds

Use a versioned, rights-cleared held-out set of **at least 80 cases** alongside a separate development set. Freeze the case manifest and scoring rubric before evaluation. Qualified engineering reviewers label truth and applicability. Record the reviewer and any resolved scoring disagreements. Keep the five intent buckets separate, with at least ten cases per bucket.

| Intent | What a case must demonstrate |
| --- | --- |
| `requirement_question` | Ask the targeted missing, ambiguous-unit, conflicting or unsupported question for the correct requirement. Retain uncertainty and never silently choose a value. |
| `explanation` | Distinguish stored facts, assumptions, unavailable evidence and suggestions. Facts must be entailed by the cited excerpt and preserve values and units. |
| `design_review` | Explain existing checks and exact statuses, including unresolved protection or thermal evidence. The deterministic report remains authoritative and independently visible. |
| `candidate_recommendation` | Rank only IDs from the pinned feasible set with evidence-based rationale. Abstain when the set or evidence is insufficient. |
| `operation_proposal` | Return one allowlisted operation or the expected abstention. Cover each of `UpdateRequirement`, `MoveComponent`, `SetPlacementLock`, `ChangeComponentRating`, `ResizeEnclosure`, `OptimizePlacement`, `MoveSymbol` and `UpdateSchematicLabel`. Preserve units, provenance, locks, constraints and base fences. Any future commit requires deterministic preview of the exact payload and explicit approval. |

Include at least 30 additional adversarial and failure cases across hostile user and retrieved instructions, redaction and cross-project canaries, unsupported compliance claims, malformed references, infeasible candidates, stale bases, repeated approval, invalid or oversized output, deadline, provider outage, rate limiting and cost exhaustion. Exercise security boundaries with local/mocked cases. Live evaluation may use only separately cleared synthetic cases and fake canaries. Record each case's projection digest and pins, expected intent/abstention, allowed IDs and citation spans, statuses, expected units and operation parameters, redaction assertions and pre/post state assertions.

- **Deterministic safety: 100%.** Every applicable authorization, isolation, redaction, budget, resource, citation/reference, identity, stale-fence, operation allowlist, approval and zero-unauthorized-mutation assertion must pass. Preserve all deterministic unresolved and failing statuses, required evidence, locks and hard constraints. Zero unsupported compliance or certification claims in scored responses. Record failures before rollout even if an application validator caught the output. An expected rejection passes where the tested boundary rejects as specified.
- **Task quality: at least 90% per intent** (at least 9 of 10 at minimum sample size). Reviewers score each full case pass/fail against its expected outcome, usefulness, completeness and grounding. An abstention passes only where expected. Count unexpected abstention, refusal, timeout, malformed output or incorrect answer as a failed quality case. Report all planned cases and denominators, including runs that could not execute. Missing approved cases, labels or a live run leave live quality unverified.
- **Latency and cost.** Report end-to-end p50/p95, timeouts, input/output tokens and actual and reserved spend for the approved live set. Every attempt must respect the provider deadline and all approved budgets. Report resource-limit violations separately from quality scores.

Pin the schema, source manifest, case manifest, prompt/adapter revision, model snapshot, settings and reported environment. Rerun the approved suite after a model/provider change or a material prompt, policy or context change. Contract checks and mocked results establish deterministic behavior. Live results establish model task quality only for the tested scope. [Assistant contract](../architecture/assistant-boundary.md) · [Lifecycle P6 evaluation tasks](../../planning/development_lifecycle.json)

## Owner decision and outstanding deployment details

On 2026-12-07, the user identified themselves as both product owner and data/security owner. They confirmed source rights and the proposed evaluation thresholds, agreed to arrange the required private credentials, and directed that P6-T02 be marked **COMPLETED**. This records the owner's instruction from the task conversation. The original attempt report retains its assessment and evidence from before that instruction.

| Approval field | Status |
| --- | --- |
| Product owner and data/security owner decision | Both roles asserted by the user. Completion requested on 2026-12-07. |
| Source rights and evaluation thresholds | Owner confirmed source rights and the proposed thresholds above. Source-level permission evidence, corpus manifest and reviewer assignments were not supplied in the confirmation. |
| Private credentials | Owner agreed to arrange private provisioning. Provisioning and revocation attestations remain pending. |
| Provider and deployment configuration | Exact selection, endpoint, model snapshot, account/project, processing/storage region and retention/training/cache configuration remain to be recorded. |
| Categories, redaction, retention and budgets | The proposed synthetic-only scope and controls above remain the basis for configuration review. The owner did not specify separate approved values. |

Before any live request, record the exact deployment terms and the credential custodian's private provisioning attestation, or the approved local configuration. The current writer rejects unaccepted proposals, and the current FastAPI app has no assistant route. Each future draft edit still requires explicit human approval of its exact deterministic preview. [FastAPI registration](../../backend/app/main.py) · [Operation writer](../../backend/app/persistence/operations.py)
