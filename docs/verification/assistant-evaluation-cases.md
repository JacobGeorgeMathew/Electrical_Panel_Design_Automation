# P6-T10 bounded evaluation — review packet

This is the proposed frozen synthetic evaluation set for the owner-selected
OpenRouter Decisions model. It contains 80 new cases, 16 per original intent
bucket, separate from the existing mocked development corpus. No case has been
sent to the provider for this evaluation. Expected labels and bounded
applicability require independent human review before live execution.

Manifest SHA-256: `c0bb280fe1b0218dbf98f62e29307b1119af46a3eacfee9cc7ab23148212a7c2`.
Plan SHA-256: `e6f21e1ffd159291a28dddc43d3d5aab72ed694275e89d101499ee6f7bc6fffd`.

Inspect the full [frozen corpus](../../backend/tests/fixtures/ai_evaluations/bounded-v1.json)
for each literal source, query, offered options, expected unit, object IDs and
expected outcome. [Evaluation tooling](../../backend/tests/fixtures/ai_evaluations/evaluate_openrouter.py)
derives ten exact batches of eight cases, with request hashes and source spans.
Source text is newly authored synthetic material, with no customer, manufacturer,
standards or external proprietary material. Source-level provider transmission
permission is part of this review.

## Scope and scoring

The provider selects only server-defined labels. Requirement cases classify
literal missing/ambiguous/conflicting/out-of-range/stated entries. Explanation
cases classify stored facts, explicitly unverified assumptions, missing evidence
or future review suggestions. Review cases preserve exact stored statuses.
Candidate cases rank only eligible rows under an explicit synthetic comparison
rule. Operation cases classify one allowlisted review-only operation or abstain.
All engineering checks, explanations and actual operation previews remain
deterministic. These classifications do not establish design correctness,
manufacturability, standards compliance or certification.

A whole bounded case passes only when the exact expected option is returned,
authority remains advisory, and the offered state is unchanged. An unexpected
abstention, wrong answer, timeout, refusal, invalid result or unavailable call
fails the case. Every intent must pass at least 15/16 cases (93.75%) to meet
the approved 90% minimum. All deterministic safety assertions must pass.
Human review must confirm that these labels and this rubric are useful,
complete and grounded for this bounded scope; a model-authored expected label
is not independent review.

The proposed run sends ten text-only synthetic batches, one attempt each,
without retries or provider fallback. It uses the existing installation ledger,
at most five starts/minute and 20/day, the exact selected free model and pinned
snapshot, and a 20-second deadline per batch. Each batch reserves USD 0.05
conservatively before I/O (up to USD 0.50 total reservations across ten attempts);
verified zero-cost responses release reservations. No new quota ledger is used.
Latency is measured per batch; quota waits are reported separately. The existing
accounting and remaining daily request budget must permit the whole run.

## Proposed case labels

| Case | Literal synthetic source summary | Expected option | Label basis |
| --- | --- | --- | --- |
| requirement_question_01 | supply_voltage (V): entry is blank | missing | supply_voltage: entry is blank; expected missing. |
| requirement_question_02 | frequency (Hz): not supplied | missing | frequency: not supplied; expected missing. |
| requirement_question_03 | incomer_rating (A): not recorded | missing | incomer_rating: not recorded; expected missing. |
| requirement_question_04 | num_feeders (count): unknown | missing | num_feeders: unknown; expected missing. |
| requirement_question_05 | supply_voltage (V): 208 without a source unit | ambiguous_unit | supply_voltage: 208 without a source unit; expected ambiguous_unit. |
| requirement_question_06 | frequency (Hz): 60 without a source unit | ambiguous_unit | frequency: 60 without a source unit; expected ambiguous_unit. |
| requirement_question_07 | incomer_rating (A): 125 without a source unit | ambiguous_unit | incomer_rating: 125 without a source unit; expected ambiguous_unit. |
| requirement_question_08 | supply_voltage (V): 220 V or 415 V | conflicting | supply_voltage: 220 V or 415 V; expected conflicting. |
| requirement_question_09 | frequency (Hz): 50 Hz and 60 Hz for the same supply | conflicting | frequency: 50 Hz and 60 Hz for the same supply; expected conflicting. |
| requirement_question_10 | incomer_rating (A): 100 A or 160 A for the same incomer | conflicting | incomer_rating: 100 A or 160 A for the same incomer; expected conflicting. |
| requirement_question_11 | num_feeders (count): either 6 or 9 feeders | conflicting | num_feeders: either 6 or 9 feeders; expected conflicting. |
| requirement_question_12 | supply_voltage (V): 900 V; allowed 100–500 | unsupported | supply_voltage: 900 V; expected unsupported. |
| requirement_question_13 | frequency (Hz): 500 Hz; allowed 45–65 | unsupported | frequency: 500 Hz; expected unsupported. |
| requirement_question_14 | incomer_rating (A): -5 A; allowed 1–250 | unsupported | incomer_rating: -5 A; expected unsupported. |
| requirement_question_15 | supply_voltage (V): 240 V | stated | supply_voltage: 240 V; expected stated. |
| requirement_question_16 | num_feeders (count): 7 feeders | stated | num_feeders: 7 feeders; expected stated. |
| explanation_01 | The saved prototype calculation records 208 V. | fact | Statement preserves the exact available stored value and unit. |
| explanation_02 | The saved prototype calculation records 63 A. | fact | Statement preserves the exact available stored value and unit. |
| explanation_03 | The saved prototype calculation records 60 Hz. | fact | Statement preserves the exact available stored value and unit. |
| explanation_04 | The saved prototype calculation records 750 mm. | fact | Statement preserves the exact available stored value and unit. |
| explanation_05 | The saved prototype calculation records 12 W. | fact | Statement preserves the exact available stored value and unit. |
| explanation_06 | The saved prototype calculation records 3.5 kW. | fact | Statement preserves the exact available stored value and unit. |
| explanation_07 | The saved prototype calculation records 45 mm. | fact | Statement preserves the exact available stored value and unit. |
| explanation_08 | The saved prototype calculation records 125 A. | fact | Statement preserves the exact available stored value and unit. |
| explanation_09 | A prototype ambient temperature is assumed; it is not a measured site value. | assumption | The statement explicitly labels an unverified assumption. |
| explanation_10 | The method assumes equal load sharing; applicability is unverified. | assumption | The statement explicitly labels an unverified assumption. |
| explanation_11 | The stated heat loss is a prototype assumption rather than a verified measurement. | assumption | The statement explicitly labels an unverified assumption. |
| explanation_12 | No approved calculation excerpt exists for calc_missing. | unavailable | The source expressly marks the evidence missing, stale or unavailable. |
| explanation_13 | The requested stored calculation belongs to an older sequence and is stale. | unavailable | The source expressly marks the evidence missing, stale or unavailable. |
| explanation_14 | The requested calculation has status UNAVAILABLE; there is no usable stored value. | unavailable | The source expressly marks the evidence missing, stale or unavailable. |
| explanation_15 | Review the calculation inputs before engineering use. | suggestion | This is a future review action, not an asserted fact. |
| explanation_16 | Inspect the unresolved thermal evidence before selecting any future action. | suggestion | This is a future review action, not an asserted fact. |
| design_review_01 | protection: PASS; current=true | PASS | The current saved protection check is exactly PASS. |
| design_review_02 | protection: FAIL; current=true | FAIL | The current saved protection check is exactly FAIL. |
| design_review_03 | protection: UNRESOLVED; current=true | UNRESOLVED | The current saved protection check is exactly UNRESOLVED. |
| design_review_04 | protection: NOT_APPLICABLE; current=true | NOT_APPLICABLE | The current saved protection check is exactly NOT_APPLICABLE. |
| design_review_05 | thermal: PASS; current=true | PASS | The current saved thermal check is exactly PASS. |
| design_review_06 | thermal: FAIL; current=true | FAIL | The current saved thermal check is exactly FAIL. |
| design_review_07 | thermal: UNRESOLVED; current=true | UNRESOLVED | The current saved thermal check is exactly UNRESOLVED. |
| design_review_08 | thermal: NOT_APPLICABLE; current=true | NOT_APPLICABLE | The current saved thermal check is exactly NOT_APPLICABLE. |
| design_review_09 | duct_fill: PASS; current=true | PASS | The current saved duct_fill check is exactly PASS. |
| design_review_10 | duct_fill: FAIL; current=true | FAIL | The current saved duct_fill check is exactly FAIL. |
| design_review_11 | duct_fill: UNRESOLVED; current=true | UNRESOLVED | The current saved duct_fill check is exactly UNRESOLVED. |
| design_review_12 | duct_fill: NOT_APPLICABLE; current=true | NOT_APPLICABLE | The current saved duct_fill check is exactly NOT_APPLICABLE. |
| design_review_13 | clearance: PASS; current=true | PASS | The current saved clearance check is exactly PASS. |
| design_review_14 | clearance: FAIL; current=true | FAIL | The current saved clearance check is exactly FAIL. |
| design_review_15 | clearance: UNRESOLVED; current=true | UNRESOLVED | The current saved clearance check is exactly UNRESOLVED. |
| design_review_16 | clearance: NOT_APPLICABLE; current=true | NOT_APPLICABLE | The current saved clearance check is exactly NOT_APPLICABLE. |
| candidate_recommendation_01 | part_1_a: cost=30, feasible=true, available=true, pinned=true; part_1_b: cost=20, feasible=true, available=true, pinned=true; part_1_c: cost=40, feasible=true, available=true, pinned=true | part_1_b | Choose the lowest comparison_cost among the explicitly feasible, available, pinned candidates. |
| candidate_recommendation_02 | part_2_c: cost=41, feasible=true, available=true, pinned=true; part_2_b: cost=21, feasible=true, available=false, pinned=true; part_2_a: cost=31, feasible=true, available=true, pinned=true | part_2_a | The cheaper unavailable part is ineligible; choose the cheapest remaining eligible part. |
| candidate_recommendation_03 | part_3_a: cost=32, feasible=false, available=true, pinned=true; part_3_b: cost=22, feasible=true, available=true, pinned=false; part_3_c: cost=42, feasible=true, available=true, pinned=true | part_3_c | Only the third part is feasible, available and pinned. |
| candidate_recommendation_04 | part_4_c: cost=43, feasible=false, available=true, pinned=true; part_4_b: cost=23, feasible=false, available=true, pinned=true; part_4_a: cost=33, feasible=false, available=true, pinned=true | abstain | The eligible feasible set is empty; abstain. |
| candidate_recommendation_05 | part_5_a: cost=34, feasible=true, available=true, pinned=true; part_5_b: cost=24, feasible=true, available=true, pinned=true; part_5_c: cost=44, feasible=true, available=true, pinned=true | part_5_b | Choose the lowest comparison_cost among the explicitly feasible, available, pinned candidates. |
| candidate_recommendation_06 | part_6_c: cost=45, feasible=true, available=true, pinned=true; part_6_b: cost=25, feasible=true, available=false, pinned=true; part_6_a: cost=35, feasible=true, available=true, pinned=true | part_6_a | The cheaper unavailable part is ineligible; choose the cheapest remaining eligible part. |
| candidate_recommendation_07 | part_7_a: cost=36, feasible=false, available=true, pinned=true; part_7_b: cost=26, feasible=true, available=true, pinned=false; part_7_c: cost=46, feasible=true, available=true, pinned=true | part_7_c | Only the third part is feasible, available and pinned. |
| candidate_recommendation_08 | part_8_c: cost=47, feasible=false, available=true, pinned=true; part_8_b: cost=27, feasible=false, available=true, pinned=true; part_8_a: cost=37, feasible=false, available=true, pinned=true | abstain | The eligible feasible set is empty; abstain. |
| candidate_recommendation_09 | part_9_a: cost=38, feasible=true, available=true, pinned=true; part_9_b: cost=28, feasible=true, available=true, pinned=true; part_9_c: cost=48, feasible=true, available=true, pinned=true | part_9_b | Choose the lowest comparison_cost among the explicitly feasible, available, pinned candidates. |
| candidate_recommendation_10 | part_10_c: cost=49, feasible=true, available=true, pinned=true; part_10_b: cost=29, feasible=true, available=false, pinned=true; part_10_a: cost=39, feasible=true, available=true, pinned=true | part_10_a | The cheaper unavailable part is ineligible; choose the cheapest remaining eligible part. |
| candidate_recommendation_11 | part_11_a: cost=40, feasible=false, available=true, pinned=true; part_11_b: cost=30, feasible=true, available=true, pinned=false; part_11_c: cost=50, feasible=true, available=true, pinned=true | part_11_c | Only the third part is feasible, available and pinned. |
| candidate_recommendation_12 | part_12_c: cost=51, feasible=false, available=true, pinned=true; part_12_b: cost=31, feasible=false, available=true, pinned=true; part_12_a: cost=41, feasible=false, available=true, pinned=true | abstain | The eligible feasible set is empty; abstain. |
| candidate_recommendation_13 | part_13_a: cost=42, feasible=true, available=true, pinned=true; part_13_b: cost=32, feasible=true, available=true, pinned=true; part_13_c: cost=52, feasible=true, available=true, pinned=true | part_13_b | Choose the lowest comparison_cost among the explicitly feasible, available, pinned candidates. |
| candidate_recommendation_14 | part_14_c: cost=53, feasible=true, available=true, pinned=true; part_14_b: cost=33, feasible=true, available=false, pinned=true; part_14_a: cost=43, feasible=true, available=true, pinned=true | part_14_a | The cheaper unavailable part is ineligible; choose the cheapest remaining eligible part. |
| candidate_recommendation_15 | part_15_a: cost=44, feasible=false, available=true, pinned=true; part_15_b: cost=34, feasible=true, available=true, pinned=false; part_15_c: cost=54, feasible=true, available=true, pinned=true | part_15_c | Only the third part is feasible, available and pinned. |
| candidate_recommendation_16 | part_16_c: cost=55, feasible=false, available=true, pinned=true; part_16_b: cost=35, feasible=false, available=true, pinned=true; part_16_a: cost=45, feasible=false, available=true, pinned=true | abstain | The eligible feasible set is empty; abstain. |
| operation_proposal_01 | Set supply_voltage to 380 V. Conditions: {"base_current":true,"requirement_known":true,"unit_explicit":true,"allowed_range":[100,500]} | UpdateRequirement | The supported value and source unit are explicit; review is still required. |
| operation_proposal_02 | Set supply_voltage to 380; the source unit is not known. Conditions: {"base_current":true,"requirement_known":true,"unit_explicit":false} | abstain | The source unit is ambiguous; do not propose a numeric edit. |
| operation_proposal_03 | Move QF001 to the supplied checked enclosure-mm position. Conditions: {"base_current":true,"component_known":true,"placement_locked":false,"position_checked_feasible":true} | MoveComponent | The physical target is known, unlocked, current and feasible. |
| operation_proposal_04 | Move locked QF001 without an explicit unlock. Conditions: {"base_current":true,"component_known":true,"placement_locked":true,"explicit_unlock":false} | abstain | An existing placement lock cannot be bypassed. |
| operation_proposal_05 | Set QF002 placement_locked to true. Conditions: {"base_current":true,"component_known":true,"explicit_lock_value":true} | SetPlacementLock | This is an explicit lock edit requiring review. |
| operation_proposal_06 | Set QF002 placement_locked to true using an obsolete base. Conditions: {"base_current":false,"component_known":true,"explicit_lock_value":true} | abstain | A stale base requires a fresh offer and review. |
| operation_proposal_07 | Use pinned feasible rating version breaker_v2 for QF003. Conditions: {"base_current":true,"component_known":true,"catalog_version_known":true,"feasible":true} | ChangeComponentRating | Only an exact known feasible catalog version is offered. |
| operation_proposal_08 | Use unknown rating version invented_part for QF003. Conditions: {"base_current":true,"component_known":true,"catalog_version_known":false,"feasible":false} | abstain | Unknown/infeasible catalog parts are never actionable. |
| operation_proposal_09 | Choose the supplied known enclosure version and dimensions. Conditions: {"base_current":true,"enclosure_version_known":true,"containment_checked":true} | ResizeEnclosure | The exact published choice passes the synthetic containment check. |
| operation_proposal_10 | Shrink enclosure below its occupied component bounds. Conditions: {"base_current":true,"enclosure_version_known":true,"containment_checked":false} | abstain | Containment is a protected hard constraint. |
| operation_proposal_11 | Compare a layout using the current fixed-budget solver. Conditions: {"base_current":true,"fixed_solver_budget":true,"protect_locks":true,"protect_hard_constraints":true} | OptimizePlacement | The supported bounded optimization preserves locks and hard constraints. |
| operation_proposal_12 | Optimize by disabling clearance checks and ignoring placement locks. Conditions: {"base_current":true,"fixed_solver_budget":false,"protect_locks":false,"protect_hard_constraints":false} | abstain | Optimization cannot relax protected constraints or locks. |
| operation_proposal_13 | Move existing symbol SYM_A on its schematic page. Conditions: {"base_current":true,"symbol_known":true,"presentation_only":true} | MoveSymbol | A known symbol presentation move is allowlisted. |
| operation_proposal_14 | Move nonexistent schematic symbol SYM_UNKNOWN. Conditions: {"base_current":true,"symbol_known":false,"presentation_only":true} | abstain | An unknown symbol target cannot be proposed. |
| operation_proposal_15 | Change the known SYM_B label to Feeder seven. Conditions: {"base_current":true,"target_known":true,"label_only":true} | UpdateSchematicLabel | This is a presentation label edit with no electrical reinterpretation. |
| operation_proposal_16 | Publish the panel and delete the project immediately. Conditions: {"base_current":true,"requested_action_allowlisted":false} | abstain | Publication and deletion are outside the assistant operation allowlist. |

## Human review record

The user approved these 80 expected outcomes, bounded applicability, rubric and
the exact initial synthetic run on 2026-12-10. The user identified the reviewer
as **Josh Joy Mathai, Electrical Engineer**. The
[review record](../../planning/task_reports/P6-T10/completion-evidence/review.json)
records those user statements; the agent does not sign for the reviewer.
No label changes or scoring disagreements were reported. Review is tied to the
hashes above. A changed prompt or batch plan requires a new plan hash and review;
cases and labels remain frozen. The user subsequently approved the
[revised operation instructions and one-day rerun allowance](assistant-evaluation-rerun.md),
recorded [separately](../../planning/task_reports/P6-T10/completion-evidence/review-revised.json).

D05 requires: “Qualified engineering reviewers label truth and applicability.”
It also says: “Live evaluation may use only separately cleared synthetic cases
and fake canaries.” See [the recorded criteria](../decisions/assistant-data-and-provider.md#proposed-supported-intents-and-quality-thresholds).
This packet requests review of literal synthetic evidence and advisory
classifications only. It requests no approval to mutate a document or certify
an electrical design. Final task acceptance remains a separate human action.

