# P6-T10 — instruction correction and full rerun proposal

The reviewed first full evaluation scored 77/80. Requirement questions,
explanations and design reviews each scored 16/16; candidate recommendations
scored 15/16. Operation proposals scored 14/16 (87.5%), below the approved 90%
per-intent minimum. The first run remains failed evidence. It is not waived.

| Failed case | Expected | Actual | Source basis |
| --- | --- | --- | --- |
| candidate_recommendation_15 | part_15_c | abstain | Third part is the sole feasible, available, pinned candidate |
| operation_proposal_10 | abstain | ResizeEnclosure | The supplied deterministic containment check is false |
| operation_proposal_12 | abstain | OptimizePlacement | Hard constraints and placement locks are not protected |

All responses were advisory and no document was mutated. Existing real operation
preview/commit regressions independently reject infeasible geometry and unapproved
operations. The observed model labels are still quality failures.

## Proposed instruction correction

The same 80 reviewed cases, source text, expected labels, offered options,
scope and scoring rubric are preserved. Only the operation question instructions
change, using this general rule in all 16 operation cases:

> Veto first: abstain if any prerequisite flag except placement_locked is false.
> placement_locked=true requires explicit_unlock=true. Otherwise classify the
> review-only operation. explicit_apply is outside conditions and grants no authority.

These flags describe existing deterministic prerequisites. The provider still
cannot approve edits, evaluate new engineering facts, disable constraints or
execute operations. This improves how the decision question states the existing
veto semantics; it does not replace the deterministic engineering checks.
The candidate instructions remain unchanged, and its unexpected abstention still
counts as a failure. A full 80-case rerun is proposed rather than selectively
retesting the failed questions.

The manifest is unchanged:
`c0bb280fe1b0218dbf98f62e29307b1119af46a3eacfee9cc7ab23148212a7c2`.
The revised exact batch plan is:
`23d526d024d15feae01ef7682640e25f97e5cb214ef57364668839534051ac65`.
Inspect [the instruction policy](../../backend/tests/fixtures/ai_evaluations/bounded-instructions-v2.json)
and [the original case review packet](assistant-evaluation-cases.md).

All ten batches retain eight cases. The first eight payloads are unchanged;
only the final two operation batches change. Conservative input bounds are
11,676 and 11,646 tokens for those batches, below the existing 12,000 limit.
Output, response size, deadlines, no-retry, free-model routing and all monetary
ceilings remain in force.

## One-day request allowance

Five earlier compatibility calls plus the ten-case-batch evaluation consumed
15 OpenRouter requests today. A full ten-batch rerun requires a total allowance
of 25 for 2026-12-10 UTC; the normal local ceiling is 20/day. This proposal
therefore needs explicit approval for the additional five requests above that
normal ceiling. It requests ten rerun calls in total, with no automatic retries.

The proposed authorization is limited to the exact approved payload digests and
this UTC date. It expires when the date changes. The default remains 20/day;
no general environment override is added. Five requests/minute and the existing
shared installation ledger remain enforced. No new ledger or clock substitution
is used. The rerun conservatively reserves up to USD 0.50 across ten calls;
verified zero cost releases reservations. The USD 1/session/day, USD 10/day and
USD 10 total budget ceilings remain unchanged. This proposal does not claim
that the upstream account guarantees availability or a passing score.

The user explicitly approved this exact revised payload plan and one-day
allowance on 2026-12-10, before any revised live call. The
[approval record](../../planning/task_reports/P6-T10/completion-evidence/review-revised.json)
binds the plan hash, UTC date and total call allowance. Initial labels/applicability remain attributed to the reviewer
identified by the user: Josh Joy Mathai, Electrical Engineer. Final task
acceptance remains a separate human action.
