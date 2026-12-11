# Assistant evaluation corpus v1

## Reviewed bounded evaluation

`bounded-v1.json` is a separate, frozen 80-case synthetic bounded-decision set
with 16 cases per original intent bucket. The user approved its labels,
applicability, rubric and transmission, and identified Josh Joy Mathai,
Electrical Engineer, as reviewer. The approval is recorded separately from the
immutable authored corpus; its initial `PENDING_HUMAN_REVIEW` metadata describes
its creation state, not a later approval assertion.

`evaluate_openrouter.py --plan` derives exact source spans/digests and batch
payload hashes without network access. Live execution requires a separate human
record matching both manifest and plan SHA-256 values. Eight cases share each
batch; all 80 cases remain in the per-intent denominators even on failure or
partial execution. Wrong answers, unexpected abstentions, refusals, timeouts and
unavailable results fail quality. A 16-case bucket needs at least 15 passes to
meet 90%. Typed labels cannot execute an operation or establish engineering truth.

The first full run is retained as failed evidence. `bounded-instructions-v2.json`
states the existing operation prerequisite vetoes explicitly; it changes no case,
label, offered option or threshold. The user approved the revised plan and a
same-day exact-payload request allowance, recorded in the linked review evidence.
That allowance expires at the UTC date boundary; normal configuration stays at
20/day. Never edit dates, create a fresh ledger or clear old reservations to
bypass a limit. A future rerun needs a valid current authorization and review.

From `backend/`, after the exact review and private configuration are in place:

```sh
.venv/bin/python -m tests.fixtures.ai_evaluations.evaluate_openrouter --plan
.venv/bin/python -m tests.fixtures.ai_evaluations.evaluate_openrouter --policy tests/fixtures/ai_evaluations/bounded-instructions-v2.json --review-record REVIEW_RECORD.json --env-file .env
```

The reviewed scope is advisory classification with deterministic engineering and
prose. It is narrower than generating arbitrary assistant JSON. See the
[case packet](../../../../docs/verification/assistant-evaluation-cases.md),
[rerun approval](../../../../docs/verification/assistant-evaluation-rerun.md) and
[evaluation results](../../../../docs/verification/assistant-evaluation.md).

## Historical development contract vectors

`corpus-v1.json` contains 80 synthetic development contract vectors (16 per
intent), 33 hostile output vectors, four retrieved instruction attacks and four
unsupported claim strings. It contains no customer, manufacturer or standards
material. It was authored for P6-T10; independent truth/applicability review is
pending. These cases are neither a held-out corpus nor approved live payloads.

`test_ai_proposals.py` freezes exact mock responses, units, IDs, citation spans,
statuses and operation parameters. It checks all eight operation types remain
unaccepted. Mutation assertions compare the complete input object. PostgreSQL
cases compare complete saved documents and operation history, and require no
retained proposal after a hostile/physically invalid response. Existing tests in
that module cover stale bases, expiry, rejection, altered reviews, concurrent
approval, rollback, cross-project lookup and same-key replay.

Run from `backend/` with the backend environment:

```sh
.venv/bin/python -m pytest tests/test_ai_proposals.py -q -ra
PANEL_RUN_POSTGRES_TESTS=1 .venv/bin/python -m pytest tests/test_ai_proposals.py -q -ra
```

Use only the repository's disposable PostgreSQL fixtures. The second command
requires private administration configuration; it must never target development
data as the fixture.

`live_smoke.py` is an explicit opt-in runner for the two already approved D05
clarification prompts from `app.ai.gemini_smoke`. It pins the approved model,
disables retries, uses the installation's shared quota ledger, and reports
digests, checks, latency, token reservations and reconciled usage. It does not
send this corpus. Run only under the approved synthetic smoke configuration:

```sh
.venv/bin/python -m tests.fixtures.ai_evaluations.live_smoke --env-file .env
```

The environment file is parsed as data and never sourced or printed. The API
does not attest billing tier: expected free-tier spend is zero, actual billed
cost and monetary reservation are reported as unavailable. Preserve existing
quota accounting; do not redirect it to a fresh ledger to bypass limits.

For live acceptance, reviewers must freeze a separate rights-cleared held-out
manifest with at least 80 cases and at least ten per intent. Each label must
specify expected outcome/abstention, useful and complete answer criteria, source
digests/spans, allowed IDs, pins, units, unresolved statuses, operation parameters,
redaction assertions, and pre/post-state assertions. Record reviewer identities
and disagreements. Score each whole case pass/fail; unexpected abstention,
timeout, refusal, invalid JSON and unavailable calls fail quality. Do not omit
unrun cases from denominators. Require 90% per intent and 100% deterministic
safety, including zero unsupported certification claims. Citation membership
alone does not establish semantic grounding; the decoder deliberately does not
judge truth. Review provider-authored prose independently.

Pin case/source manifests, schema, prompt/adapter source hashes, model snapshot
and settings. Any model/provider or material prompt/context/policy change must
rerun the same approved suite before rollout. See
[evaluation evidence](../../../../docs/verification/assistant-evaluation.md).
