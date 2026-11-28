# P4 engineering verification evidence

P4-T15, attempt 1. Software verification of the prototype Distribution Board
(DB), on branch `phase_4` at `e96825952351571a81d2b34dbdbc430d8543c699`.
This evidence does not grant engineering approval or task acceptance.

## Scope and authority

The [D03 decision](../decisions/approved-db-methods-and-data.md),
[reference review pack](../../backend/tests/fixtures/engineering_reference/README.md),
[load-aware preview](../engineering/db-engineering-preview.md),
[thermal screen](../engineering/thermal-screen.md), and
[aggregate validation contract](../architecture/aggregate-validation.md) were
checked against source. The qualified reviewer remains unavailable, as already
recorded in the prerequisite human overrides. No further approval was inferred.

Publisher examples and agent-prepared worksheets remain `REVIEW_PENDING` with
null reviewer, decision, date and signature. Their arithmetic is an independent
software expectation, not a signed engineering oracle. No approved reference
case can currently be exercised as a released full/incremental engineering design.
The reference suite recomputes the publisher voltage/current/passive-temperature
arithmetic and three synthetic worksheets. The two publisher terminal-range
examples remain review inputs; they have no approved product fixture running
through the complete generation pipeline.

The legacy full generator and incremental stages still use the prototype
calculation/selection path. Opt-in load schedules are blocked there; the new
M01–M05, constrained selection and functional/ERC composition run through a
separate read-only preview. M08 is a read-only saved-revision assessment.
Consequently, passing either preview or physical generation is insufficient to
claim completed reviewed DB engineering.

## Versions and supported software domain

| Evidence family | Exact software/method pins | Input domain and remaining limits |
| --- | --- | --- |
| Availability assessment | `db-methods-proposed-1`; M01–M05 `0.1.0`; `db-rules-proposed-1` | DB current-based load schedule `1.0.0`, explicit units/states/evidence. Methods stay proposed and assessments unresolved; no formulas or approval are inferred. |
| Numeric preview | M01–M05 `0.2.0`; `db-numeric-screens-1` | Single-supply radial DB; sinusoidal steady state; 1P LN or balanced 3P LL as supported by each request; explicit exact product/table/route evidence. No extrapolation, motor starting, harmonic or alternative-supply approval. |
| Numeric source editions | S01 `29478`, S03 `29756`, S04 `29541`, S05 `29653`; D03 `review-packet-v1-PENDING` | Registry source revision IDs provide traceability, not current-source revalidation or qualified applicability. M02's assembly basis remains pending. |
| Feeder selection | `db-constrained-selection-1`, method `0.2.0`, rule `db-numeric-screens-1` | Synthetic lighting 10 A L1, socket 28 A L2 and balanced 35 A cases; pinned `version-small`, `version-medium`, `version-three-pole`, product equivalents and `cable-1`. Explicit current/cable/fault/voltage/frequency constraints; no complete protection or product approval. |
| Functional intent/ERC | `db-functional-1`, `db-erc-1`, `db-terminal-path-rules-1` | Bounded radial source/incomer/bars/individual feeder/outlet plus optional SPD; supplied phase/N/PE roles, clamp data and permanent equivalences. Topological protection is separate from clearing/fault qualification. |
| Physical transforms | `geometry_transforms/orthogonal-v1.json`; source `geometry/transforms.py` pinned in `design_baselines/pins.json` | Enclosure mm, catalog-local terminal anchors, exact version and mounting/orientation permission. Explicit -90/0/90/180 degree poses only, fixture tolerance 0.000001 mm; unknown angles and missing permission fail. Synthetic catalog evidence is test-only. |
| Placement optimization | CP-SAT existing-cabinet path; saved PDM `validation_policy` `strict-v1`; catalog `synthetic-version-1` and synthetic enclosure versions | Fixed infrastructure, orientation and depth; X/Y at 0.001 mm; hard locks, zones, mounting, access, clearance and independent validation. Baseline limits: 4 mm DIN, 20 mm plate, 5 mm wire, 0.45 W/L. Tests also change actual saved policy content without relabeling it. Scores rank feasible candidates; solver success does not establish routability. |
| Reviewed routing software | `duct-Manhattan-A*/data-v1`, `reviewed-v1`; `synthetic-conductor-version`, `synthetic-duct-version` | Synthetic 2.5 mm² CLASS5 Cu/PVC ferrule, 4 mm OD and 1 A clamp, exact internal duct dimensions/fill/segregation/bend evidence. Fan-out/wire separation remains unresolved even with a geometric pass. |
| M08 loss ledger | `db-thermal-screen/1`; synthetic `device-1` / `catalog-1` / component version `v1` | Synthetic 16 A, 35 degC, `test-condition`, DEVICE loss 2.5 W; explicit quantity/PER_POLE variants. Exact confirmed current/ambient/configuration points only. No interpolation, rated-current substitution, inferred heat-transfer data or temperature formula. Every overall result stays unresolved. |
| Full-generation baselines | `db-pipeline-4`, `panelstudio-primitives/3`; `db-requirements-2`, `db-calculations-3`; other registered stages `db-<stage>-1` | Frozen `db-12`/`db-16`: 415 V, 3 phases, 50 Hz, 250 A incomer, 20% spare, neutral, IP54. Enclosures `ENC_800_1200_300` / `ENC_1000_1200_300`; prototype JSON catalogs only. No actual load-based sizing or certification. |
| Direct GLB helper compatibility | `panelstudio-primitives/2` | `test_panel_assembly.py` explicitly checks the helper's default version-2 serialization. Persisted baseline/revision GLBs above use explicit version 3. Neither verifies native CAD execution. |
| Detached scheduler fixtures | `fixture-engine-1`, `fixture-db-1`, `fixture-rules-1`, `fixture-components-1`, `fixture-enclosures-1`, `fixture-hardware-1` | Explicit test adapters over frozen baseline content. These aggregate fixture IDs do not represent reviewed published catalog versions. PostgreSQL tests separately resolve actual disposable-database row versions. |

Per-request numeric outputs retain input/evidence IDs, method/rule versions and
hashes; selection retains feeder, component/product/cable versions and rejected
candidate reasons. CEM/PDM/net/connection/terminal/route IDs are compared across
schematic, BOM and CAD projections. Thermal entries retain their exact operating
point and version. No software `MET`, `FEASIBLE_SCREEN`, `CALCULATED`, geometric
`PASS`, or legacy `FINAL_VALIDATED` state is accepted here as engineering release.

## Cross-path acceptance matrix

| Cases exercised | Executable evidence | Required interpretation |
| --- | --- | --- |
| Publisher arithmetic, synthetic normal/equality/infeasible worksheets | `test_engineering_reference.py`, `test_numeric_screens.py` | Publisher M05 result 5 V cable / 15 V total / 3.75%, absolute tolerance 0.001, remains unapproved. Synthetic calculations and exact-boundary checks cannot sign the worksheets. |
| Missing fault/derating/length and each missing required numeric quantity; unrounded limits, malformed units and nonfinite values | `test_method_registry.py`, `test_numeric_screens.py`, `test_load_requirements.py` | Missing/unsupported inputs remain unresolved or are rejected; known inequalities produce violated results. Legacy cable/drop/thermal estimates are unresolved. |
| Mixed loads, feasible alternatives, hard catalog locks, missing fault/capacity, insufficient interruption, wrong poles/voltage/frequency and stale versions | `test_constrained_selection.py`, `test_db_engineering_preview.py` | Soft preferences cannot override hard filters. Complete preview remains unresolved/pending review; failed numerical predicates remain violated. |
| Grounded/neutral/protection paths, dangling/misphased/overcapacity endpoints, conductor/net distinction and stable projection IDs | `test_db_functional_erc.py`, `test_electrical_consistency.py` | Explicit supported graph/configuration only; no virtual earth evidence or fault-clearing claim. |
| Missing current, complete unapproved load schedule, absent SPD and undersized pinned cabinet | New `test_phase4_engineering_acceptance.py` plus stage/baseline suites | Full generator, forced full stages and incremental dirty closure return `INVALID_REQUIREMENTS`, `LOAD_METHOD_UNAVAILABLE`, `CATALOG_INCOMPLETE` and `NO_FEASIBLE_ENCLOSURE`, respectively. No CAD stage executes; input snapshots and fixture project stay unchanged. |
| Zone, overlap, mounting, service access and thermal-density violations | New `test_phase4_engineering_acceptance.py`, `test_locked_placement.py`, `test_physical_operations.py` | Identical supplied placement is rejected by manual validation, generation physical adapter and locked optimization. The new fixture deliberately removes wiring to isolate placement; downstream routing is independently mandatory. |
| Exact terminal transforms, rotation exclusion, depth/offset/contact boundaries | `test_geometry_transforms.py`, `test_rotated_routing.py`, `test_wire_engine.py` | Catalog-local anchors transform once; connection/terminal IDs survive routing. Unsupported geometry cannot gain permission from normalization. |
| Duct capacity/bend boundaries, clamp count/current, segregation, absent conductor/duct data, blocked/disconnected trunks | `test_routing_capacity.py`, `test_panel_assembly.py`, `test_wire_engine.py` | Exact data required in reviewed path; failures do not fall back to free air. Positive data-backed routes retain unresolved fan-out/separation. |
| Hard locks, infrastructure edits, explicit invalid drafts and atomic undo | `test_locked_placement.py`, `test_infrastructure_operations.py`, `test_stage_equivalence.py` | Impossible locks remain infeasible; Save does not regenerate or publish invalid geometry. Full/incremental derived outputs agree or both raise reconciliation conflicts. |
| Changed rule/version/policy, stale algorithm and corrupt cache | New `test_phase4_engineering_acceptance.py`, `test_stage_cache.py`, `test_stage_equivalence.py` | Changed exact rule pins invalidate signatures even with equal arithmetic. Unavailable calculation algorithm is rejected in full/incremental passes before old calculation execution. This is a compatibility guard, not a successful approved-method upgrade. |
| Thermal exact/partial/zero ledger, unmatched operating points, ambiguous/assembly bases, missing enclosure/current/ambient and overflow | `test_thermal_screen.py`, `test_validation_report.py` | Every M08 result unresolved, temperature outputs null; saved validation projection is read-only and engineering release ineligible. |
| Concurrency, rejection atomicity and immutable history | `test_operations_concurrency.py`, `test_operation_persistence.py`, `test_revision_integrity.py`, `test_revision_reader.py`, `test_publish_service.py` | Optimistic fences and immutable snapshots/artifacts remain authoritative. Verified only to the extent executed below. |

The manual handler intentionally checks known placement against a copy without
stale routes. Full generation and optimization use the same authoritative
`ValidationEngine`, and full/incremental routing uses `DuctRouter`. Publication
and CAD require subsequent complete physical validation. These shared physical
checks do not make the separate electrical preview part of the generation DAG.

Path eligibility also differs: optimization requires exact server-owned reviewed
enclosure/device evidence, while nominal-zero legacy generation and manual drafts
can lack that evidence. The aggregate still retains unresolved engineering
families. The demonstrated parity applies to the same supplied physical inputs
and policy; it cannot establish universal reviewed-method/data parity across all
application paths.

## Executed checks

| Check | Working directory and command | Result |
| --- | --- | --- |
| Full unit profile | `backend/`: `.venv/bin/python -m pytest -ra --junitxml=/tmp/panelflow-p4-t15-unit.xml` | Exit 1: 994 passed, 197 skipped, 1 failed. Only failure: stale source-manifest pin check, detailed below. 195 PostgreSQL-dependent skips and 2 opt-in timing skips. |
| Full isolated PostgreSQL profile | `backend/`: `PANEL_RUN_POSTGRES_TESTS=1 .venv/bin/python -m tools.run_ci_postgres --junitxml=/tmp/panelflow-p4-t15-postgres.xml` | Exit 1: 1,179 passed, 2 opt-in timing skips, same single source-pin failure. All 194 enabled PostgreSQL-fixture cases passed. Disposable database teardown audit PASS. |
| Final added cross-path unit cases | `backend/`: `.venv/bin/python -m pytest tests/test_phase4_engineering_acceptance.py -ra --junitxml=/tmp/panelflow-p4-t15-focused.xml` | Exit 0: 11 passed, 1 PostgreSQL-dependent skip. Includes the two algorithm-drift cases added after full-suite collection. |
| Final added cases with PostgreSQL | `backend/`: `PANEL_RUN_POSTGRES_TESTS=1 .venv/bin/python /tmp/panelflow-p4-t15-focused-postgres.py` | Exit 0: 12 passed, no skips. Changed-rule signatures force execution despite equal outputs; a second full pass reuses all exact new signatures. Old cache rows and saved project/document/revision/snapshot/artifact rows remain unchanged. Disposable database teardown audit PASS. |
| Frontend consistency | `frontend/`: `npm test` | Exit 0: 35 suites, 161 tests passed; no skips. |

The full PostgreSQL profile collected before the new file existed; the full unit profile
collected its initial 10 cases. Final focused runs cover all 12 final cases.

The first sandboxed unit invocation stalled at the in-process API client and
was interrupted (exit 130). The first sandboxed PostgreSQL preflight failed
(exit 1). Both full profiles above completed after approved escalation. Logs
and JUnit files are under `/tmp/panelflow-p4-t15-{unit,postgres,focused,focused-postgres}.*`;
frontend output is `/tmp/panelflow-p4-t15-frontend.log`. They are local artifacts;
the [attempt report](../../planning/task_reports/P4-T15/attempt-01.md) records
commands, exits, failures and unrun work. Backend warnings were the existing
Starlette/httpx deprecation and a deliberate corrupted-input serializer warning.
No production build, browser E2E, manual WebGL, desktop/native CAD, hardware or
qualified engineering verification was performed.

Backend working directory was `<repository>/backend`; interpreter was the
existing `.venv/bin/python` with executable/prefix verified before tests.
Environment matches the preserved baseline pins: Python 3.14.10, OR-Tools
9.15.6755, Shapely 2.2.0, Pydantic 2.14.1 and NumPy 2.5.4. No dependencies were
installed or environments replaced. PostgreSQL tests use repository-owned
disposable databases and temporary assets, with maintenance metadata/CREATEDB
preflight and before/after database-name audit. No development fixture or
application database migration was substituted.

## History and fixture integrity

All 14 files in `engineering_reference`, `design_baselines`, `catalog_reviewed`
and `geometry_transforms` were compared byte-for-byte with starting HEAD using
`git show`. No differences were found. No fixture expectation, reference review
field, baseline hash, source pin, migration, published catalog or historical
revision was rewritten in this attempt.

| Preserved review/baseline file | SHA-256 |
| --- | --- |
| `engineering_reference/published-cases.json` | `68d54507bdb71dad13de22f1923a5c966eed5f89f6071989a590bc28c3ce8790` |
| `engineering_reference/worked-cases.json` | `99a192b262e7779352a84a04dba8660f2b0e7850624b89cf5d946980c10e6fca` |
| `engineering_reference/sources.json` | `0360370860d080ac3279f51a3850b124cf87835f1cc8f54ffff3f4b273956fdf` |
| `design_baselines/db-12.observed.json` | `eb478cac2bb58787d389eb3a490462e0cd64e99275e198711b16b1b9071bbc82` |
| `design_baselines/db-16.observed.json` | `f4d64e101d32946ddd318cc323865be4c57efa1fb396cd96199f64e43b6b409b` |
| `design_baselines/pins.json` | `d0a01a22b1bcfe9f3fb76e3f5957c5a1462d1f48a38e72ad57b61bd06e07d3dd` |

Paths in this table are relative to `backend/tests/fixtures/`. The baseline
tests regenerate each case twice and compare the complete observation, including
CEM/PDM, schematic, CAD, BOM, package, GLB and FreeCAD-script hashes without
normalizing identities, floats or solver details. The recorded principal hashes
are:

| Output | `db-12` SHA-256 | `db-16` SHA-256 |
| --- | --- | --- |
| Complete package | `4fa22e5d5ba28b367678830fe6fbd6e94c8881a39cb97c94befd0f04731ed6ab` | `977c783c471cc71abeb8665d66f8bcaa17287aa92abf9ccca3b61eeefded70c8` |
| CEM | `c168dd2b2995adc5d707d09d46b3ce2996580ba5f91e024d19e8f3d484c0eb93` | `d2f5a1802a9a5cf7bebb3e65adad1f788bdb1abf4ba5289ca606da70af806d5b` |
| PDM | `838444abd695ca6479e46152dd1abec33dbca04b2fc075941bcf18d8dfdba47e` | `6c431acbfcb8e0b26e547a2e356e463789f874b65fda1b544a8079b06b8eba2b` |
| GLB | `9d61d0dd3e48c971b0210f3b51b610d06ecde1743732cf9866d035cdf7e29fbc` | `456a042c56d04f7decba5f9b8295694d74096618bb4f9eae28e72d53d0c106a2` |
| FreeCAD script | `b6a70138757a8f3666e46af8dacda10f0b1a8cf5b70b3f444f73ed0f9a5b5725` | `4cc1ea86219727c6981e249237658d16267870b2028b4c9ad2583e97e049e24b` |

### Source-manifest regression found

`test_design_baselines.py::test_input_and_version_pins` fails against starting
HEAD. A read-only `pins()` comparison identified four changed source files plus
one unrecorded new source, all introduced by P4-T14 (`git show HEAD`):

| Source path under `backend/` | Manifest SHA-256 | Current SHA-256 |
| --- | --- | --- |
| `app/models/validation.py` | `8662596fcd06ab5f4b398a9a1b83e3b452e85a7a1a055aeb73cd9d8ad52e948f` | `c270b695f8e86ca0d75ac4035bc373742a6220e9b4ad97120adf55d885162097` |
| `app/services/enclosure_engine.py` | `2f35d8390d3e262489ebc7c8ccea5f690d23009f40f9d42d68974936c1459f76` | `bee016cbf8895655b63028fd8ba3d017de3eb78ac9e89b565b70c64e1384345a` |
| `app/services/validation_engine.py` | `6cfc9bc078d5eb1bd1570aa03833f21073591812ff04838e6b049f82ee4be0fc` | `001e57b1d746447d10a36ef07a8eebf6e7b780097c02b0e07391f52463b17a76` |
| `app/services/validation_report.py` | `d8dd2cfd95756f229b75f5288d3655fb1bb1de9a44bd4b60ccfd1e74e1c0b3dc` | `42a83ef17b07d034f839109fc95c6bc4a41cafca671392d67bf2d26b4abb93b7` |
| `app/engineering/thermal_screen.py` | Absent | `57e6f9de532cf760bd2a115343343170fa706be899c04729049be26b75aed367` |

The enclosure/validator changes are explanatory docstrings. The validation
contract/projection adds the unresolved thermal assessment. Source-manifest
freshness and unchanged generated output are separate assertions. The failing
manifest check is preserved as a finding; no expectation was regenerated to
make this verification green. A future repair should review these exact changes,
update only source inventory metadata, and rerun the exact output comparisons.

## Acceptance disposition

1. **UNVERIFIED — every accepted engineering result cites exact versions and
   supported input domain.** The version/domain matrix and synthetic traceability
   checks are documented, but there is no qualified accepted engineering result,
   approved numerical oracle or complete actual catalog envelope. The separate
   preview is not an approved full/incremental engineering pipeline. No universal
   path-equivalence or certification claim is established.
2. **PASS for the executed software fixture matrix — invalid/missing cases fail
   or remain unresolved, and historical hashes remain unchanged.** All covered
   rejection, unresolved-status, independent arithmetic, physical-boundary,
   concurrency, cache/version and history tests passed. Exact baseline output
   hashes and all 14 source fixture files remain unchanged. The stale source
   inventory is a separate failing regression check and is not waived.

Overall assessment: **PARTIALLY_COMPLETED**. Both full software profiles retain
the same source-manifest failure; required `engineering_review` is **NOT_RUN**.
Qualified applicability, signed independent reference cases/tolerances, real
approved complete catalog data and human task acceptance remain outstanding.
The source-manifest repair described above also needs verification. This attempt
does not execute the subsequent release-approval task.
