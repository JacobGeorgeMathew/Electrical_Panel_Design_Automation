# OpenRouter bounded decisions

The owner selected `perplexity/pplx-decider-flash-v1.3:free` on 2026-12-10 and
confirmed that explanations and engineering checks should remain deterministic.
This integration uses `POST https://openrouter.ai/api/alpha/decisions` with
backend-only Bearer credentials. It sends text-only synthetic state and named
questions. It does not send images or execute workflows from probability scores.

OpenRouter's [Decisions guide](https://openrouter.ai/docs/guides/features/decisions)
and [schema reference](https://openrouter.ai/docs/guides/features/decisions-schema)
describe typed probabilistic answers, rather than generated prose. PanelFlow
therefore exposes `AssistantService.decide` separately from `generate`.

## Configuration and use

Set these privately in the backend process, using the existing key location:

```dotenv
AI_PROVIDER=OpenRouter
OPENROUTER_API_KEY=
OPENROUTER_MODEL=perplexity/pplx-decider-flash-v1.3:free
```

Provider names are case insensitive; model identity is exact. No other model,
provider or credential is substituted. The backend still does not automatically
load `.env`. A sample is in [backend/.env.example](../../backend/.env.example).
Requests use the exact `:free` slug; responses may identify that slug or the
explicitly verified snapshot `perplexity/pplx-decider-flash-v1.3-20261112`.
Unrecognized snapshot changes fail closed. Both requested model and reported
version are retained in successful result metadata.

Trusted backend callers construct a `DecisionRequest` containing a text `state`
and 1–20 server-owned questions. `noul` has `true`/`false` criteria, `choice`
has 2–50 named options and `score` has 2–10 ordered rubric levels. State is limited
to 8,000 characters; redaction and conservative input-token preflight also apply.
Use the exact `decision_payload(request)` digest in `OpenRouterPilotAuthorization`
after reviewing that payload, then call `AssistantService.from_environment` and
`decide(request_id=..., session_id=..., request=...)`. Providers receive no
request/session identifiers, document fences, write handles, tools or approval.

Results contain only validated offered answers, verified input/output counts,
reported zero cost, `persisted=false` and `authority=ADVISORY_ONLY`. Refusals,
unknown/missing question IDs, unexpected types, unoffered options, invalid
probabilities/rubrics, changed model and missing usage/cost fail closed. A valid
answer is advisory and does not establish engineering correctness. The complete
deterministic report remains authoritative. Existing deterministic requirement
extraction, explanations, recommendations, previews and explicit Apply paths
retain their behavior. The UI has not acquired a remote generative capability.

Generic `generate` calls on this decision-only provider return
`CONTEXT_UNAVAILABLE` before egress. They must not be interpreted as successful
explanations or operation proposals. Adding a new model or generative endpoint
requires a reviewed integration and rerunning its approved evaluation suite.

## Resource and privacy controls

The adapter pins the endpoint and free model, disables redirects, retries and
provider fallbacks, requests zero-price routing, and bounds network work by the
20-second deadline. Responses are limited to 32 KiB and actual usage must stay
within 12,000 input/2,000 output tokens. The Decisions API has no documented
generative output-token parameter; output limits are enforced through bounded
questions, response size and usage validation rather than a remote generation cap.

Each call reserves up to USD 0.05 in the shared existing `usage.sqlite3` ledger.
Session USD 1/day, deployment USD 10/day and total USD 10 limits remain shared
with previous monetary-provider records. A provider switch does not clear them.
Atomic limits permit at most five OpenRouter requests per minute and 20 per UTC
day across sessions/processes. Verified zero reported cost releases the monetary
reservation. Unknown usage retains it. An unexpected nonzero charge is rejected;
API-reported spend is not an independent account billing attestation.

Credentials come only from `OPENROUTER_API_KEY`. State, question instructions
and criteria text are redacted before digest authorization. Raw prompts,
responses, upstream error bodies and credentials are not stored in the ledger
or printed by the smoke runner. Real customer/company data and upstream
retention/region approvals are outside this bounded synthetic integration.

## Verification

From `backend/`, use the backend interpreter:

```sh
.venv/bin/python -m pytest tests/test_openrouter_provider.py tests/test_assistant_provider.py tests/test_gemini_provider.py tests/test_assistant_contracts.py tests/test_ai_proposals.py tests/test_assistant_context.py tests/test_assistant_requirements.py tests/test_assistant_explanation.py tests/test_assistant_recommendations.py tests/test_local_session.py -q -ra
.venv/bin/python -m app.ai.openrouter_smoke --env-file .env
```

The first command uses mocked transports. PostgreSQL cases skip unless explicitly
enabled with disposable fixtures. The second sends exactly two synthetic
clarification classifications, once each, using the installation's shared quota
ledger. It reports whole-case outcomes, projection digests, tokens, API-reported
cost, reservations and latency without raw responses. Do not redirect it to a
new ledger to evade existing reservations.

Final scoped regressions on 2026-12-10: **307 passed, 21 PostgreSQL cases skipped**,
exit 0, including 44 new OpenRouter cases. The suite covers typed answers,
hostile/malformed responses, unknown choices, refusals, probability/rubric
validation, deadlines, no retries, redaction, model/snapshot changes, atomic
cross-session quotas and shared monetary reservations across provider changes.

Final live smoke: **2/2 passed**, exit 0. Missing voltage selected `missing`;
unitless current selected `ambiguous_unit`. Latencies were 1,112.562 ms and
1,570.676 ms, respectively (nearest-rank p50/p95 for this two-case run). Both
reported the pinned dated snapshot and zero cost. Total verified usage was
317 input + 2 output tokens; both monetary reservations reconciled to zero.

The initial two calls and one diagnostic call failed model identity validation
because OpenRouter returned the dated snapshot rather than the routing slug.
The diagnostic inspected safe metadata only. Those three failures are preserved;
their conservative reservations total USD 0.15 and remain held. Across all five
live compatibility calls, two were accepted and three were rejected. The final
passing run followed an explicit snapshot compatibility fix and regression tests;
earlier failures are not omitted from the record or treated as passing cases.

The initial offline run had 40 passes and one new test-fixture failure: an eager
mock response attempted gzip decoding before the adapter could inspect its
encoding header. Using a streamed mock exercises the actual bounded streaming
path; final hostile-encoding rejection passed. No runtime validation was relaxed.

Evidence and commands are in the
[provider-switch addendum](../../planning/task_reports/P6-T10/provider-switch-2026-12-10.md).
PostgreSQL, browser, hardware WebGL, desktop and native CAD checks were not rerun
for this backend provider change. Prior [P6-T10 evaluation](assistant-evaluation.md)
and attempt-01 remain preserved. This two-case smoke qualifies only the tested
classification scope. A subsequent user-reviewed full evaluation and rerun now
meet the approved bounded per-intent thresholds: 79/80 overall, with every bucket
at or above 93.75%. See the current [P6-T10 evaluation](assistant-evaluation.md)
for the first failed run, explicit instruction correction, reviewer approval,
one-day request allowance, 485-test isolated regression and six-browser-test
evidence. Human task acceptance remains separate.
