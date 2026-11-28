# D04 — Bounded DB engineering release claims

P4-T16 · attempt 1 · prepared by `electrical_engineering_agent` (Codex),
2026-11-28. Decision authority: qualified electrical engineer and product owner.

**PENDING HUMAN REVIEW. Approved engineering scope: none.**

This is a review packet and claim disposition, not a signed acceptance.
The qualified engineer is unavailable under the recorded prerequisite deferral.
No D04 decision or signature has been supplied by either required approver.
JacobGM's P4-T15 task override permits lifecycle progress with recorded exceptions;
it does not approve methods, reference values, catalog rights or release claims.
The academic D02 acceptance and deferred D03 decision retain their stated scope.

## Evidence baseline

Inspection baseline: branch `phase_4`, commit
`f477fb71a25a07b9d3316395071946a6de6e02c9`; starting worktree clean.
The [P4-T15 evidence](../verification/phase-4-engineering-evidence.md) and
[attempt report](../../planning/task_reports/P4-T15/attempt-01.md) are the supplied
software evidence. Their results below are historical runs, not reruns in P4-T16.
The input packet describes its earlier starting commit `e968259`; D04 binds the
exact evidence bytes now available, without extending those test results.

| Bound input | SHA-256 |
| --- | --- |
| P4-T15 evidence, linked above | `bd16aeb614e7d435b69827812230cb9e78e5b409361f449a7f28d391432b3565` |
| [D03 methods/data decision](approved-db-methods-and-data.md) | `803ae428e5a434f14dac51c2322b7a40fe5f361fcc97f216eb9e514810962c46` |
| [Publisher fixtures](../../backend/tests/fixtures/engineering_reference/published-cases.json) | `68d54507bdb71dad13de22f1923a5c966eed5f89f6071989a590bc28c3ce8790` |
| [Synthetic worksheets](../../backend/tests/fixtures/engineering_reference/worked-cases.json) | `99a192b262e7779352a84a04dba8660f2b0e7850624b89cf5d946980c10e6fca` |
| [Baseline pins](../../backend/tests/fixtures/design_baselines/pins.json) | `d0a01a22b1bcfe9f3fb76e3f5957c5a1462d1f48a38e72ad57b61bd06e07d3dd` |

| Historical P4-T15 check | Recorded result and implication |
| --- | --- |
| Full backend unit profile | Exit 1: 994 passed, 197 skipped, 1 failed. Skips: 195 PostgreSQL and 2 opt-in timing cases. Required software profile did not pass. |
| Full isolated PostgreSQL profile | Exit 1: 1,179 passed, 2 timing skips, same 1 failure. All 194 enabled PostgreSQL-fixture cases passed; disposable-database teardown audit passed. Required full profile did not pass. |
| Final cross-path cases | Unit exit 0: 11 passed, 1 PostgreSQL skip. Isolated PostgreSQL exit 0: 12 passed, no skips. These cover the final additions after full-suite collection. |
| Frontend unit profile | Exit 0: 35 suites, 161 tests passed, no skips. |
| Engineering review | NOT_RUN: no qualified signed independent fixtures, applicability or accepted complete real catalog envelope. |

The shared full-profile failure is
`test_design_baselines.py::test_input_and_version_pins`: four changed source hashes
and the absent `thermal_screen.py` inventory entry from P4-T14. Read-only hash
inspection in P4-T16 confirms those five differences remain. P4-T15 records
unchanged generated output hashes and 14 unchanged fixture files; source-inventory
freshness remains a separate failed check. No pin or expectation is repaired or
waived here. No backend/frontend suites, build, native CAD, hardware or independent
engineering checks ran in P4-T16. External source authenticity, currentness and
usage rights have not been revalidated by this packet.

## Numeric evidence for independent review

All eight cases below await review. Both fixture files retain `REVIEW_PENDING`
and null reviewer, date, decision and signature. Values and tolerances are recorded
expectations, not approved installation limits. Source identities/locators are in
the [reference pack](../../backend/tests/fixtures/engineering_reference/README.md).

| Fixture | Recorded inputs and numerical expectation | Residual limit / proposed comparison |
| --- | --- | --- |
| `publisher-voltage-normal` | Balanced 3P, 400 V LL, 100 A, PF 0.8, 50 m, 35 mm² Cu; coefficient 1 V/(A·km), upstream 10 V. Cable 5 V; total 15 V = 3.75%. | Absolute tolerance 0.001 in each output's unit needs acceptance. Neither the project limit nor route-integrated conductor suitability is approved. |
| `publisher-current-normal` | Active input 140 kW, 400 V LL, PF 0.85; recorded rounded current 238 A. | Absolute tolerance 0.5 A. Active-power example only; no shaft-power assumption or authorization of power inputs in the current-based contract. |
| `publisher-terminal-boundary` | Part 3044102; two flexible conductors with TWIN ferrule and plastic sleeve, each 2.5 mm²: section predicate true. | Boolean, no epsilon; joint current, accessory/configuration applicability and rights remain unresolved. |
| `publisher-terminal-infeasible` | Same exact configuration, each 4 mm²: section predicate false. | Another single-conductor range cannot override this limit. No approved full product fixture. |
| `publisher-passive-thermal` | Q=400 W, effective A=2.08 m², k=5.5 W/(m²·K), ambient 35 °C. Recorded rounded rise 35 K and internal 70 °C; false against example target 55 °C. | Absolute tolerance 0.05, per-output rounding needs review. Specific blocked-side/back cubicle; preceding inconsistent publisher device-loss step excluded. This formula is not enabled in runtime M08. |
| `db-screen-normal` | Synthetic phase demands [12,13,12] A; separate 10% reserved maximum 14.3 A. Capacity 28×0.87×0.8=19.488 A; Ib=13 A, In=16 A, I2=23.2 A, fault 8 kA versus interruption 10 kA: declared predicates true. Loss 28.14 W; rise 2.5581818182 K; internal 37.5581818182 °C against synthetic 45 °C: isolated predicate true. | Whole panel UNRESOLVED. Thermal segment is separately balanced, not a solution of the unbalanced demand network. No approved factors, products or heat-transfer data. |
| `db-screen-boundary` | Synthetic Ib=In=Iz=32 A, I2=46.4 A; fault=interruption=10 kA: declared predicates true at equality. 55 W gives 5 K rise and 45 °C internal at 40 °C ambient, equal to synthetic limit. Two 2.5 mm² TWIN conductors and NS 35/15 rail satisfy only recorded section/profile predicates. | Whole panel UNRESOLVED. Equality supplies no uncertainty margin. Zero conductor loss is an isolated input, not permission to omit losses. |
| `db-screen-infeasible` | Synthetic capacity 20×1×0.7=14 A, Ib=25 A, In=16 A, I2=23.2 A; fault 11 kA versus interruption 10 kA: predicates false. 56 W gives 5.0909090909 K rise and 45.0909090909 °C internal, above 45 °C. Each 4 mm² TWIN conductor and NS 15 profile fail recorded predicates. | Whole panel UNRESOLVED with known screen failures. Display rounding cannot turn a failure into acceptance. |

The three synthetic worksheets record scalar absolute tolerance 0.000001;
per-output units and suitability remain unsigned. Their thermal worksheets use
A=2 m² and k=5.5 W/(m²·K), not approved enclosure data. Software recomputation of
these worksheets and selected publisher arithmetic is covered by
[reference tests](../../backend/tests/test_engineering_reference.py), not by an
independent engineer's calculations. Missing fault data, missing terminal
configuration and unsupported hotspot inference explicitly expect UNRESOLVED.
No whole-panel accepted engineering result exists.

## Candidate method and data envelope

This table is the implemented software boundary presented for review, not an
approved domain. [D03](approved-db-methods-and-data.md) governs applicability and
data rights; the [P4 evidence version matrix](../verification/phase-4-engineering-evidence.md#versions-and-supported-software-domain)
retains the detailed synthetic catalog/version IDs. No actual complete reviewed
manufacturer catalog or permitted-use manifest is available.

| Capability / exact software pin | Candidate boundary | Approval blocker |
| --- | --- | --- |
| M01–M05 numeric `0.2.0`, `db-numeric-screens-1`; preview `db-preview-1` / `db-prototype-preview-1` | Single-supply radial AC DB, sinusoidal steady state; 1P LN or balanced 3P LL as supported by each request. Exact evidenced quantities, scenario, product/table/configuration and route references; no extrapolation. | Qualified method, units, input bounds, equality, margins and per-output tolerances unapproved. S01/S03/S04/S05 pinned revisions `29478`/`29756`/`29541`/`29653`; M02 basis is D03 `review-packet-v1-PENDING`. Pins are traceability, not adoption. |
| M01 demand | Per-line RMS current schedule, explicit per-load factors/phase assignments, scenario, optional separate reserve; per-phase magnitude envelope. | No reviewed real schedule/factors or exact unbalanced phasor/neutral-duty solution. |
| M02 busbar | Exact supplied assembly/configuration, continuous/neutral rating, voltage/frequency, derating, RMS withstand at exact duration and peak withstand. | Complete internal-DB assembly, supports and fault/derating evidence and dedicated signed case absent. No generic copper area or 125% approval. |
| M03 protection | Supplied fixed-device current, interruption, protected poles, voltage/frequency, explicit minimum-fault trip time and energy predicates. | No approved complete disconnection, earthing, fault/curve/energy and product envelope. Topological protection is insufficient. |
| M04 conductor | Exact table-row capacity, explicit temperature/grouping factors, current and supplied fault-energy comparisons. | Adopted/permitted tables, installation/termination conditions and complete signed selections missing. Route length alone cannot rate a cable. |
| M05 voltage drop | One-way route mm plus explicit external/service m; matching R/X/PF or coefficient basis, supply reference, upstream drop and explicit project limit. | Actual approved route-integrated cable case, temperature/formation data and project limit absent. No default 15 m or inferred resistance. |
| Feeder selector `db-constrained-selection-1` | Hard current/pole/voltage/frequency/fault/cable constraints, exact version locks, deterministic ranking after hard filtering. | `version-small`, `version-medium`, `version-three-pole`, `cable-1` are synthetic fixtures; feasible ranking is not complete product/protection approval. |
| Functional/ERC `db-functional-1`, `db-erc-1`, `db-terminal-path-rules-1`; M06 partial | Explicit radial source/incomer/bars/individual feeder/outlet, optional SPD; real terminal/N/PE roles and evidenced permanent groups; count/material/section checks. | Clamp current, ferrules/accessories/torque, full termination and bonding inventory unreviewed. No invented virtual earth evidence. |
| M07 physical prototype; transforms `orthogonal-v1.json`; policy `strict-v1` | Permitted -90/0/90/180° poses, exact catalog-local anchors, enclosure mm; 0.000001 mm fixture tolerance. Placement X/Y resolution 0.001 mm. Saved baseline limits 4 mm DIN, 20 mm plate, 5 mm wire and 0.45 W/L. | Limits are prototype assumptions, not insulation/buildability or thermal approval. Saved policy content is authoritative; matching version labels alone do not prove equal rules. Full real mounting/service/assembly evidence absent. |
| Routing `duct-Manhattan-A*/data-v1`, policy `reviewed-v1` | Exact conductor/clamp/duct/fill/segregation/bend evidence. Blocked or disconnected trunks fail; no free-air fallback. | Positive reviewed-path tests use synthetic 2.5 mm² CLASS5 Cu/PVC ferrule, 4 mm OD and 1 A clamp data. Fan-out/wire separation remains unresolved; no complete buildability approval. |
| M08 `db-thermal-screen/1` | Read-only exact-current/ambient/configuration/version device-loss ledger, explicit DEVICE/PER_POLE quantities. Synthetic reference point: 16 A, 35 °C, 2.5 W DEVICE loss. | Every overall result UNRESOLVED, temperature outputs null. No interpolation/current-squared scaling, assembly-loss reconciliation, complete conductor/contact losses, enclosure heat transfer or reviewed limits. |
| Full/incremental generator `db-pipeline-4`, `db-requirements-2`, `db-calculations-3`; persisted GLB `panelstudio-primitives/3` | Frozen `db-12`/`db-16`: 415 V, 3P, 50 Hz, 250 A incomer, 20% spare, neutral, IP54; prototype catalogs and recorded enclosures. | Legacy demonstration calculations/selection only. Load schedules are blocked by `LOAD_METHOD_UNAVAILABLE`; load-aware preview is outside the generation DAG. No end-to-end reviewed upgrade or universal engineering parity established. |

Source checks: [calculation engine](../../backend/app/services/calculation_engine.py),
[preview service](../../backend/app/services/db_engineering_preview.py),
[numeric registry](../../backend/app/engineering/rules.py),
[physical stages](../../backend/app/services/stages/physical.py),
[orchestrator](../../backend/app/services/orchestrator.py),
[thermal implementation](../../backend/app/engineering/thermal_screen.py).
This decision changes none of these paths, version pins or saved revisions.

## Unsupported cases and unresolved checks

Excluded from the proposed envelope: other panel archetypes; multiple or alternate
supplies and generation/export; PEN or N–PE bonds; harmonic/transient/motor-start
studies; exact unbalanced multiphase solutions; parallel-conductor sharing;
selectivity/cascading; adjustable-trip curve interpolation; extrapolated product
tables; internal-busbar approval from busway data; hotspot or validated temperature
rise from W/L; manufacturing readiness or standards certification.

Missing required inputs, unknown applicability, stale evidence and unsigned
methods remain blocking for their dependent claim. A known failed predicate stays
failed. Unsupported cases cannot be labelled N/A merely to obtain approval.
Fixture tolerances never relax engineering limits or saved physical constraints.

The [aggregate contract](../architecture/aggregate-validation.md) and
[snapshot adapter](../../backend/app/services/validation_report.py) retain required
C01–C09 engineering families and M08 as unresolved with unknown applicability.
The [outcome model](../../backend/app/models/validation.py) derives
`engineering_release_eligible`; the runtime snapshot adapter supplies no trusted
engineering-policy review reference. An empty physical violation list does not
resolve this inventory. Prototype generation still requires zero physical
violations, including warnings, with subsequent complete routing/validation.
The cross-path fixtures isolate some placement checks by removing wiring; they
cannot establish complete route or universal electrical-path parity.

## User-facing claim disposition

The following wording is prepared for human/product review. It grants no new
distribution, deployment or release authorization and does not change the UI.

| Claim ID / proposed user-facing wording | D04 disposition | Evidence required to expand it |
| --- | --- | --- |
| C-DOC: “Prototype Distribution Board design and documentation workspace.” | Software description supported by inspected source and P4-T15 evidence, subject to explicit prototype limits. No new product-owner release decision recorded. | Product owner confirms the exact audience, platforms and public wording. |
| C-PREVIEW: “Prototype numeric screening with supplied evidence; engineering review pending.” | Supported description of the separate read-only preview. `MET`/`FEASIBLE_SCREEN` covers named software predicates only. | Signed method/data scope and fixtures, then verified integration for any broader advertised workflow. |
| C-GEOMETRY: “Geometry and routing checked against the saved prototype policy.” | Bounded software description only, for the evaluated saved revision and recorded checks. Unresolved route subchecks remain visible. | Complete exact product, mounting, clamp, bend/fill/separation and physical assembly evidence plus independent verification. |
| C-ENGINEERING: “Reviewed DB engineering design”, “correctly sized and protected”, or “approved catalog selection.” | BLOCKED: all affected M01–M07 applicability, numeric/data and integration checks must be resolved for the claimed envelope; D03/D04 signatures absent. | Named engineer signs exact domain, methods, fixtures/tolerances, real catalog versions and applicable complete checks; product owner accepts bounded wording. |
| C-THERMAL: “Safe operating temperature”, “validated temperature rise”, or “hotspot limits met.” | BLOCKED: M08 unresolved, null temperatures; prototype 0.45 W/L screen and worksheet temperatures do not support these claims. | Independently approved thermal applicability, complete losses and enclosure data, signed cases and any required physical testing. |
| C-REGRESSION: “All required verification passed” or “fully verified P4 release.” | BLOCKED: prior full profiles failed source-inventory pins and engineering review did not run. Passing focused suites do not waive either. | Review/repair source inventory without changing expected outputs, rerun relevant required profiles, obtain engineering and product decisions. |
| C-CAD: “Manufacturing-ready CAD”, “verified native FreeCAD/STEP output”, or “exact physical build.” | BLOCKED by absent native/platform and physical verification in this evidence. GLB/script hashes verify regression bytes only. | Separately authorized native execution/reopen/platform and physical dimensional/assembly verification. No later lifecycle task is executed here. |
| C-COMPLIANCE: “Certified”, “standards compliant”, “approved for manufacture/installation”, or “all DBs supported.” | BLOCKED; outside this software acceptance and its bounded DB envelope. | Independent applicable physical/compliance process and responsible human authority outside Codex; a software test or D04 signature alone cannot establish these claims. |

Suggested limitation accompanying prototype descriptions:

> PanelFlow is a prototype Distribution Board design tool. Calculations, catalog
> geometry and physical limits require qualified review. Preview results and
> generated documents do not establish safe installation, manufacturing readiness
> or standards compliance. Required unresolved checks block engineering claims.

## Independent physical and compliance work

If physical safety, manufacturing, installation or compliance claims are requested,
the responsible qualified humans must first define the applicable jurisdiction,
standards editions, assembly/product configurations, inspection/test plan,
competent test body where required, and evidence/acceptance criteria. Obtain exact
manufacturer instructions, permissions and verification records. Independently
verify relevant protection/disconnection, conductor/terminal/bonding duties,
clearance/mounting/buildability and thermal behavior through the methods and
physical work that those authorities require. Record actual configurations,
measurements, calibrated instruments, tolerances, dates and accountable signatures.

This is evidence to obtain outside Codex, not a claim that a particular test list
or compliance route has been selected. Codex may implement a subsequently reviewed
method and preserve its traceability; it cannot perform physical tests, select
legal applicability on behalf of the authority, certify a panel or sign for a
person. Even eventual acceptance of a bounded method does not confer certification.

## Human decision record

| Field | Current record |
| --- | --- |
| Decision ID / revision | D04 / review packet v1, P4-T16 attempt 1 |
| Qualified electrical engineer name, role, qualification and authority | NOT SUPPLIED |
| Engineer decision, date and signature/evidence reference | NOT SUPPLIED — no acceptance inferred |
| Product owner | JacobGM, identified by prerequisite task acceptance; no D04 decision supplied |
| Product-owner D04 decision, date and signature/evidence reference | NOT SUPPLIED |
| Approved method/data scope and user-facing claim IDs | NONE |
| Approved catalog/product/configuration versions and data-rights evidence | NONE supplied under D03/D04 |
| Signed independent fixtures, per-output tolerances and evidence hashes | NONE |
| Residual limits | All blockers/exclusions above remain; no engineering release, thermal, native manufacturing or compliance claim approved |

When the deferred reviewer is available, record a new dated decision or amendment
binding the reviewed commit, this packet and exact evidence hashes. For each
accepted claim ID, specify supply/earthing/fault/load/environment/installation
bounds, exact method/rule/source/catalog/assembly versions, accepted normal,
boundary, infeasible, missing-data and unsupported fixtures, independent worksheet
provenance, units, equality/margin/rounding policy and per-output tolerances.
Explicitly list excluded cases and unresolved checks with their blocked claims;
use justified N/A only where the responsible reviewer substantiates applicability.

Resolve D03 methods/data rights separately; obtain missing complete real catalog
and integration evidence, preserve version/history immutability, and rerun the
affected checks. The engineer signs only the documented envelope. The product
owner separately accepts the precise public wording and residual limits. Neither
sign-off may waive an unresolved required engineering check for its dependent
claim. Preserve this pending record and prior reports as evidence; lifecycle
acceptance remains owned by the human/orchestrator process.

## Acceptance disposition

1. **UNVERIFIED — named engineer accepts only the documented method/data envelope.**
   Packet prepared; qualified reviewer, signed independent calculations and both
   required D04 decisions unavailable. Approved envelope remains empty.
2. **PASS at the documentation boundary — unresolved required engineering checks
   block their corresponding release claims; no software-only certification.**
   The claim table explicitly blocks those assertions and records external work
   required. Source inspection confirms existing unresolved eligibility semantics;
   no new runtime enforcement or completed engineering review is claimed.

Required `engineering_review`: **NOT_RUN**. Overall P4-T16 assessment:
**PARTIALLY_COMPLETED**. Evidence is prepared for later independent review; it has
not been delivered to or accepted by a currently named qualified engineer.
