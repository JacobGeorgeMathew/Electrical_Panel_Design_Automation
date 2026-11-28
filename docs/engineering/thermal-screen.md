# M08 thermal input screening

P4-T14 adds `backend/app/engineering/thermal_screen.py` and a read-only
`thermal_screen` projection on `GET /api/projects/{project_id}/validation`.
The schema/method interpretation is pinned as `db-thermal-screen/1`.
[D03](../decisions/approved-db-methods-and-data.md) still approves no thermal
applicability, heat-transfer data or independent numerical tolerances. Previous
human task overrides do not supply that approval. No temperature formula is
enabled, including Q/(kA), and no coefficients or applicability bounds are guessed.

## Inputs and loss accounting

`screen_thermal(ThermalScreenRequest)` is a pure Python capability assessment.
It accepts explicit external ambient in degC, per-device actual current in A,
component/catalog/version identities, quantity, loaded-pole count, exact loss
conditions, the existing engineering catalog contract, and enclosure dimensions
in mm with configuration, installation, ventilation and evidence identifiers.
Input evidence identifiers record supplied provenance; the function does not
authenticate sources or grant applicability/rights approval.

A device loss enters the partial subtotal only at one exact reviewed catalog
current, ambient and configuration point, with confirmed current/ambient and an
exact component version. DEVICE loss multiplies by explicit device quantity;
PER_POLE loss also requires an explicit loaded-pole count. The count and scenario
still require independent review. ASSEMBLY loss is unsupported because coverage
and overlap with device losses have not been reconciled. Ambiguous or unmatched
points remain unresolved. There is no current-squared scaling, interpolation,
extrapolation, substitution of rated current, or fallback to nominal `heat_loss`.

An empty or blocked ledger has a null subtotal, distinct from a matched zero-watt
point. Finite arithmetic is checked. Entries retain source IDs, component version,
operating point, loss basis and multiplier. A SHA-256 of canonical input JSON
identifies the assessment; device ordering does not change its hash or output.
Malformed units, nonfinite values, invalid signs and duplicate component identities
are rejected at the contract/execution boundary rather than yielding a success.

## Status and saved designs

Every assessment remains `UNRESOLVED`, with
`PENDING_QUALIFIED_REVIEW`. Temperature-rise and internal-temperature outputs are
always null. Callers cannot provide an approval flag or a numeric temperature
override. Reasons include absent method approval, incomplete conductor/contact
loss accounting, unavailable enclosure heat-transfer data and reviewed internal
temperature limits, missing ambient/load/
catalog/configuration evidence, and unsupported exact loss points or assembly
bases. Even a complete device subtotal is not a complete cabinet loss budget.

The saved-snapshot adapter reads ambient from an explicit saved load schedule.
The current CEM has no reviewed per-component operating-current/configuration
mapping; these inputs remain missing. It does not substitute CEM device ratings,
infer currents from connectivity, or treat nominal catalog losses as reviewed.
Enclosure dimensions do not establish exposure, ventilation or dissipation data.

The aggregate validation inventory retains a required engineering M08 check with
unknown applicability and unresolved status. Existing strict W/L selection and
physical constraints remain unchanged. The panel labels nominal losses and the
prototype W/L limit, displays missing-data reasons/assumptions from the saved
revision, and explains that neither a small W/L value nor an empty physical
violation list establishes a safe temperature, validated rise or compliance.
Unavailable, cancelled or mismatched-revision responses cannot supply a positive
thermal claim. Details refer to the generated snapshot; workspace edits do not
recalculate it.

This is a read projection: no CEM/PDM snapshot, migration, catalog, revision hash,
generation-stage version or artifact changes are needed. Its software version
does not replace any historical saved validation result or generator pin.

## Verification and remaining review

Synthetic backend tests cover exact loss accounting, partial/zero ledgers, source
and version tracing, missing/unmatched data, ambiguous/assembly bases, malformed
inputs, finite arithmetic, deterministic identity/hash handling, saved ambient
projection, and read-only validation API behavior. UI tests cover explanations,
absent data, real zero display, unavailable API results and revision mismatch.
These are software tests, not independently approved thermal reference cases.

Before implementing a temperature estimator, obtain a qualified M08 method and
applicability decision, independently calculated signed fixtures with per-output
tolerances, exact enclosure/test and device loss evidence, a reconciled complete
loss budget, and the necessary data-rights decision. A later reviewed method must
receive a new explicit version and remain distinct from validated assembly
temperature-rise testing or standards compliance.
