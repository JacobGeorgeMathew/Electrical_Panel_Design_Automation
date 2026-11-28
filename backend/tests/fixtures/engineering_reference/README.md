# DB engineering reference review pack

P4-T02, prepared 2026-11-17. Status: **REVIEW_PENDING**. Registry specification:
`docs/engineering/db-methods.md`. This pack does not enable engineering methods.

`published-cases.json` contains publisher results/limits, not application output.
Source identities, retrieval date and locators are recorded in `sources.json`.
The terminal limit cases are explicit inferences from a product connection table;
they check only that connection configuration, not total electrical suitability.

`worked-cases.json` contains synthetic normal/boundary/infeasible screens. The
arithmetic was prepared from stated inputs and the cited external method bases,
without importing PanelFlow calculation/selection code. Agent authorship is not
independent human review. Their inputs, limits and expected values need qualified
review before becoming accepted numerical oracles. PASS predicates in this data
refer only to the named screen; whole-panel engineering status stays UNRESOLVED.

No fixture represents a site survey, real approved design, catalog replacement,
standards certification or manufacturing approval. Do not update expected values
from production engine outputs. Retain old case versions when a reviewed method,
source edition or applicability boundary changes.

Review procedure:

1. Obtain original publisher documents; confirm the recorded edition/locator and
   product connection configuration. Archive permitted source evidence with hash.
2. Recalculate each value independently; record calculator/worksheet provenance,
   author and reviewer identities, qualifications and date. Check units, rounding,
   equality behavior, unsupported and missing-data cases.
3. Check every proposed method's scope, product applicability and missing catalog
   fields. Document rejected/excluded cases explicitly.
4. Record a signed applicability decision and the exact reviewed fixture hashes.
   Until then keep `reviewer`, `reviewed_at`, `decision` and `signature` null.

Known source caution: Socomec's example contains inconsistent device-loss current
text in the preceding subcalculation. Only its explicit total 400 W passive-cubicle
temperature example is anchored here; the inconsistent device-loss step is not
adopted. Voltage-drop publisher thresholds are specific to its example and are
not imported as PanelFlow's project limits.
