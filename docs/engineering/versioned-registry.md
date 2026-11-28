# Versioned DB registry implementation boundary

P4-T04, 2026-11-18. Implementation status: partial; qualified review pending.

This page records the initial unavailable-method boundary. The subsequent
user-authorized prototype execution path is documented in
[DB engineering preview](db-engineering-preview.md). That continuation adds
numeric screens, constrained selection and ERC without changing D03's review
status. Legacy calculation status annotations also changed in the continuation.

[D03](../decisions/approved-db-methods-and-data.md) approves no engineering
method, applicability range, reference tolerance or catalog sample. The
[proposed method specification](db-methods.md) remains a review input. This
implementation does not change that authority or enable its proposed formulas.

`backend/app/engineering/methods.py` registers M01 demand, M02 busbar, M03
protection, M04 conductor and M05 voltage-drop metadata at method version
`0.1.0`, registry version `db-methods-proposed-1`. Every record is PROPOSED.
`backend/app/engineering/rules.py` registers their proposed evidence eligibility
records at `db-rules-proposed-1`. Both registries require exact version lookups;
there is no latest-version fallback or request-controlled approval switch.
Metadata records, nested tuples and registry mappings are immutable.

The required-data entries identify absent contracts and expected units. They are
not complete engineering algorithms, adopted table rows, approved bounds or proof
that an input was supplied. D03 remains the review authority reference. Its
external source candidates are not fetched or adopted by this implementation.
M06–M08 and feeder selection/ERC algorithms are outside this implemented boundary.

`assess_db_methods(LoadSchedule, num_feeders=..., phases=..., archetype=...)` is a
pure internal Python interface. It revalidates the draft contract and returns
`CalculationAssessment` schema `1.0.0`, containing:

- Schedule SHA-256 and a separate hash covering the schedule and supplied
  phase/count/archetype arguments, using canonical sorted-key UTF-8 JSON.
- Input IDs derived from the scope/owner ID/field tuple, without using labels or
  values. The IDs survive renaming, reordering and value edits; the input hash
  changes when the corresponding payload changes. Array ordering and labels are
  part of the hashed payload; the hash does not normalize those edits away.
- Actual draft input values, declared units, evidence states and source evidence
  IDs. Evidence IDs refer to the supplied schedule's registry; CONFIRMED does not
  mean approved. Feeder/load identity namespaces remain distinct.
- Exact method and rule pins, UNRESOLVED status, an empty intermediate-result
  tuple, and structured unresolved records for approval, missing/unsupported
  draft data and absent method-specific contracts.

All five capabilities remain UNRESOLVED, even with a structurally complete
schedule. Fault level, derating, conductor tables, route length and matching R/X
data cannot be inferred from legacy constants or generic catalog scalar ratings.
No method executes a numeric formula, evaluates an electrical PASS/FAIL predicate,
or returns a cable section/device choice. Empty intermediate results mean nothing
ran; they are not a successful zero result. There is no approved-result schema or
general evaluator to enable by changing metadata alone.

`CalculationEngine` now includes a bounded assessment summary in its existing
`MISSING_LOAD_DATA` / `LOAD_METHOD_UNAVAILABLE` errors. Public errors contain pins,
hashes, trace count and unresolved records; full workload values and unbounded
input ID lists stay out of public diagnostics. The full trace is returned only
by the internal assessment interface. There is no new HTTP endpoint or persisted
CEM/PDM field. Existing error sanitization remains in effect.

The no-schedule legacy prototype path still calculates its previous seven
`CalculationResult` records, including fixed demand, conductor and voltage-drop
assumptions. Its `VALID` labels are not reviewed engineering passes. They must
not be used as evidence that the complete task's missing-data criterion is met.
Replacing or retiring that compatibility path remains outstanding work, together
with approved numerical execution and integration of complete calculation traces.

Successful legacy output bytes, geometry, engine/generator pins and stage algorithm
versions remain unchanged. Failed load-aware calculations cannot create successful
stage cache entries. New metadata has its own explicit versions; the regression
source inventory now hashes the engineering package as well as the modified
CalculationEngine. Baseline output observations were not regenerated.

Tests cover unavailable capabilities, exact pins, immutable metadata, stable input
references, evidence/unit/finite-value integrity, unsupported phase/archetype
guards, serialization and sanitized error summaries. These are software contract
checks, not independent numerical verification or engineering approval. Human
review must supply approved cases, source/product versions, applicability limits,
reference outputs and tolerances before numeric implementations are enabled.

P4-T04 cannot satisfy its approved-reference criterion with the present evidence.
Under the combined task's required order, P4-T05 selection and P4-T06 graph/netlist/
ERC changes are not begun. The existing cycling selector and existing graph
adapters therefore remain limitations, rather than being represented as completed
work by this registry.
