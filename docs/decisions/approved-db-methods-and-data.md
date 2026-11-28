# D03 — DB engineering methods, data rights and reference values

P4-T03 · electrical_engineering_agent · prepared 2026-11-18 · review packet v1.

**Status: PENDING HUMAN APPROVAL. No engineering method or catalog sample is approved.**

This is the designated decision-record path, not an approval certificate. The
qualified electrical engineer and catalog/data rights owner have not been named
and their decisions have not been supplied. Agent authorship cannot satisfy
either authority. This packet prepares evidence and records blockers only.

On 2026-11-18 the user stated that an expert electrical engineer is currently
unavailable and that review and approval will be done later when one is available.
This records an explicit deferral, not approval or a change to D03's authority.
No catalog/data-rights permission was supplied with that response.

## Authority and applicability

**Approved supported DB cases: none.** The following are candidates for a human
decision, not permissions to calculate or select equipment:

| Candidate case | Boundary the engineer must confirm |
| --- | --- |
| Single-supply radial AC DB, single-phase loads assigned to L1 | Exact supply voltage/reference, frequency, earthing arrangement, prospective fault conditions, load types and product/installation/environment ranges must be stated. |
| Single-supply radial AC DB, three-phase supply with explicitly assigned single-phase feeders or balanced three-phase loads | Explicit L1/L2/L3/N/PE roles, per-line RMS currents, scenario/simultaneity basis, neutral duty and assembly arrangement. Unbalanced multiphase loads need a separate method. |
| Bounded product compatibility and passive enclosure screening within either candidate case | Exact product configurations, installation and tested/applicable ranges; passing one screen does not approve the panel. |

Excluded from the proposed scope: other panel archetypes; multiple/alternative
supplies; generation/export; PEN or N–PE bonds; harmonic/transient and motor-start
studies; parallel-conductor current sharing; selectivity/cascading; unreviewed
adjustable-trip interpolation; inferred internal-busbar applicability from busway
tables; and hotspot or temperature-rise verification from scalar W/L limits.
No manufacturing readiness, standards conformity, certified design or engineering
release claim is authorized. Applicable jurisdiction, standards editions and
their permitted use remain for the qualified reviewer to specify.

[D02](approved-electrical-semantics.md) records JacobGM's academic documentation
acceptance and reported student peer review by Josh on 2026-11-14. It explicitly
defers D03; neither that acceptance nor P4-T01's manual completion supplies
qualified method approval, independent fixture sign-off or manufacturer rights.
The older [electrical-semantics ADR](../architecture/electrical-semantics-adr.md)
predates the D02 academic amendment; its proposed engineering rules remain
unapproved. M01–M08 below refer to the **DB methods registry**, not D02's separately
numbered manual-edit limits.

## Method inputs, checks and blocked capabilities

The [input specification](../engineering/db-methods.md) is PROPOSED. **Every row
below is BLOCKED for reviewed engineering use:** there is no approved input source,
method applicability decision, numeric tolerance or catalog sample. Candidate
sources describe evidence to obtain; they do not supply missing values. Inputs
not yet represented by the load contract require future contracts, not defaults.

| Method / capability | Required inputs and candidate evidence | Required checks and present blocker |
| --- | --- | --- |
| Common applicability and traceability | Identified project/site evidence for supply, voltage and its reference, frequency, earthing, prospective fault level/duration, loads and environment; engineer-selected jurisdiction/edition. Pin method/version, source document/locator/hash, catalog/assembly revision, units, ranges, input snapshot and stable feeder/load/component/terminal/connection IDs. | Review authority, applicability and input evidence states independently. A USER/DOCUMENT/METHOD reference, CONFIRMED state or `catalog` label does not establish approval. Exact scope and adopted editions are missing. |
| M01 — per-phase demand | Schedule: per-line connected current A, individual demand factor and power factor (dimensionless), feeder phase assignment, feeder/load IDs; external ambient degC, altitude m and installation description. Obtain measured/nameplate/design evidence and reviewed scenario/simultaneity factors; explicit separate reserve fraction. S01 is terminology/background. | Validate completeness, units, phase/count consistency and scenario bounds; sum by phase/scenario, report maxima and reserve separately. Review treatment of ASSUMED/DERIVED evidence. No universal 0.75 factor. Proposed reserve 0..0.5 and structural input bounds are unapproved. No reviewed scenario set or factors supplied. |
| M02 — busbar compatibility | M01 envelope; exact assembled system/configuration, In A at ambient, voltage/insulation and frequency, altitude, neutral duty, supports/span mm, Icw kA RMS with duration s, Ipk kA peak, product derating curves and assembly verification. Obtain exact manufacturer assembly records; S02 covers busway background only. | Check continuous and fault duty, neutral duty and product configuration within documented ranges. Missing internal-DB assembly/support/fault/derating evidence blocks selection; no universal 125% margin or inferred copper area. No dedicated complete reference case supplied. |
| M03 — protection screening | Ib/In/Iz/I2 A with device class and setting basis; voltage/frequency, protected/switched poles, prospective fault kA and trip duration s, earthing/disconnection requirements, voltage-specific Icu/Ics or applicable interruption rating, time-current curves/tolerances, let-through I²t A²s and peak kA, temperature/altitude corrections; coordination evidence if requested. Obtain exact product/test records; S03/S04 are candidate method references. | Reviewer must approve applicability of Ib <= In <= Iz and I2 <= 1.45 Iz, interruption, disconnection and energy predicates separately. Current inequalities alone cannot pass protection. Fault/curve/energy and product evidence absent; **reviewed protection remains unavailable**. |
| M04 — conductor selection | Material/class, section mm², insulation and conductor/termination temperatures, installation and loaded-conductor configuration; table/edition/row with capacity A, valid temperature/grouping corrections, environmental bounds, fault constant k with units/bounds and fault energy. Obtain permitted authoritative tables and exact cable data; S04 is candidate guidance. | Apply only reviewed rows/factors; check corrected Iz, terminations and thermal/fault duty. No current-density substitute, guessed factors or extrapolation. Licensed/adopted rows and matching reference selections missing. |
| M05 — route-based voltage drop | Stable PDM route/connection identity and waypoint length mm, explicit one-way external/service allowances m, current A, supply/reference V, PF, upstream drop and approved project limit; selected cable section, operating-temperature R ohm/km and X ohm/km with frequency/formation. Obtain route evidence plus exact cable data; S05 is a candidate publisher example. | Review 1P loop versus balanced 3P convention, units, operating conditions and total drop. Route length supplies no conductor rating. No 15 m or fixed unrelated resistance default. Project limit, cable R/X and approved full route case missing. |
| M06 — termination compatibility | Stable clamping-point/group identity; conductor count, material/class, area mm², lug/ferrule/accessory type; separate rigid/flexible/twin-ferrule ranges, current/bridge duty A, voltage V, strip mm, torque N·m, approach/bend envelope and permanent/removable group evidence. Obtain exact connection tables/drawings; S06 is a candidate sample only. | Check each clamp's exact configuration, count, section and electrical duty; preserve conductor IDs and installed bridge/accessory identity. Summed area or coincident endpoints grants no connection permission. Full current/accessory evidence and rights absent. |
| M07 — mounting/assembly compatibility | Enclosure/plate datums and dimensions mm, exact rail profile, height above rail, hole pattern, fasteners/torque, orientation, retainers/end stops, support spacing, loading kg/N, service/terminal/insulation clearances at declared voltage/pollution conditions; device derating and connection approach. Obtain product and assembly drawings; S06 illustrates only limited rail/dimension fields. | Check mounting and support compatibility plus saved PDM policy, geometry transforms, clearance and terminal approach. Footprints do not prove buildability. Complete assembly evidence and independent mounting/clearance cases absent. |
| M08 — loss ledger and bounded temperature screen | Device/pole/assembly W at stated current/temperature, valid loss curves, contact/conductor R and temperature basis, actual currents, enclosure material/configuration, effective exposed area m² and adjacency, k W/(m² K) or tested dissipation versus inside/outside degC, ventilation/exposure and sensitive-device limits. Obtain exact product/test data; S07 is a candidate passive example. | Reconcile losses without double counting; justify I²R and any Q/(kA) applicability. Check ambient/exposure/product bounds and report estimated temperature separately from temperature-rise verification. No generic W/L approval. Loss curves, coefficients/area applicability and approved thermal reference evidence absent; **reviewed thermal remains unavailable**. |

The status semantics proposed by the registry are: missing evidence or unsupported
conditions produce UNRESOLVED; established violations produce FAIL. An unsupported
case cannot be marked N/A merely to pass. Compare unrounded values; fixture
comparison tolerances must never relax engineering limits or saved physical
constraints. The engineer must explicitly approve numeric domains, equality
handling, uncertainty/margins, rounding and per-output tolerances.

Source inspection of [CalculationEngine](../../backend/app/services/calculation_engine.py)
confirms malformed schedules raise `INVALID_LOAD_SCHEDULE`, incomplete schedules
raise `MISSING_LOAD_DATA`, and even complete schedules raise
`LOAD_METHOD_UNAVAILABLE`. Without a schedule the legacy prototype constants still
execute, including rated-incomer demand, density-based conductor area and fixed
thermal estimates. [ComponentSelector](../../backend/app/services/component_selector.py)
still uses a fixed minimum incomer breaking rating and repeated outgoing ratings.
Those existing behaviors are not approved by this record. This documentation
adds no runtime guard and makes no claim of a new method registry implementation.

[Physical stages](../../backend/app/services/stages/physical.py) and the
[orchestrator](../../backend/app/services/orchestrator.py) retain DuctRouter and
fail on physical violations, including warnings. This decision cannot weaken
those checks, replace CEM/PDM ownership, change stable identities or mutate saved
revisions/catalog versions. Engineering eligibility remains separate from a
successful prototype generation or `VALID` calculation label.

## Reference answers and tolerances awaiting review

The [review pack](../../backend/tests/fixtures/engineering_reference/README.md)
contains five publisher-based cases and three agent-prepared worksheets. All
local review/signature fields remain null. The following are **existing proposed
fixture expectations**, not approved reference answers or manufacturer ratings
for PanelFlow. Hashes below bind the exact files for a future decision.

| Fixture ID | Recorded expectation / proposed comparison | Missing review |
| --- | --- | --- |
| `publisher-voltage-normal` | 5 V cable, 15 V total, 3.75%; fixture absolute tolerance 0.001. S05. | Independently verify example, units, coefficient basis and per-output tolerances. Its threshold is not the project's approved voltage-drop limit. |
| `publisher-current-normal` | 238 A, absolute tolerance 0.5 A for publisher rounding. S08. | Independently calculate and confirm active-power versus shaft-power basis. This does not authorize power-to-current inputs in the current-based contract. |
| `publisher-terminal-boundary` | Each 2.5 mm² in the specified two-flexible-conductor TWIN-ferrule configuration: section predicate true. S06. | Verify exact product/configuration/edition and current duty. Boolean expectation has no epsilon tolerance; joint current remains unresolved. |
| `publisher-terminal-infeasible` | Each 4 mm² in that same configuration: section predicate false. S06. | Verify source range and configuration; a different single-conductor rating cannot override it. |
| `publisher-passive-thermal` | Rounded 35 K rise, 70 degC internal at 35 degC ambient; passive screen false against the example's 55 degC target. Recorded absolute tolerance 0.05. S07. | Independently check Q=400 W, A=2.08 m², k=5.5 W/(m² K), exposure and per-output rounding/tolerances. The review pack excludes an inconsistent preceding device-loss subcalculation. |
| `db-screen-normal` | Phase demand [12,13,12] A; separate reserved maximum 14.3 A; corrected capacity 19.488 A; declared current/interruption predicates true. Loss 28.14 W, rise 2.5581818182 K, internal 37.5581818182 degC; isolated thermal predicate true. | Synthetic factors/products/limits need independent calculations and source replacement or explicit test-only disposition. Separate balanced loss segment is not the unbalanced demand network. |
| `db-screen-boundary` | Ib=In=Iz=32 A; I2=46.4 A; fault and interruption 10 kA; predicates true at equality. Loss 55 W, rise 5 K, internal 45 degC equals synthetic limit. | Independently approve equality semantics and all table/product assumptions; no uncertainty margin is supplied by equality. |
| `db-screen-infeasible` | Corrected capacity 14 A; current/interruption predicates false; 56 W gives 5.0909090909 K rise and 45.0909090909 degC, exceeding synthetic 45 degC limit. | Confirm strict failure before display rounding and reject substituted or invented product authority. |

Each `db-screen-*` case has a recorded scalar absolute tolerance of 0.000001,
whose per-quantity interpretation/units require review. Each has whole-panel
status **UNRESOLVED**, including the normal and equality cases. Their terminal
and mounting screens are partial product/configuration examples, not completed
assembly checks. `missing-fault`, `missing-terminal-configuration` and
`unsupported-hotspot` specify UNRESOLVED behavior and also need review.

[Existing reference tests](../../backend/tests/test_engineering_reference.py)
check review metadata, IDs, source links and selected arithmetic. They do not
establish independent human calculations, product rights, terminal/mounting table
correctness, every publisher output, complete protection, or full M01–M08 coverage.
No tests were rerun for this documentation-only attempt. Future sign-off must
include normal, boundary, infeasible, missing-data and unsupported cases for every
enabled method; absent coverage blocks that capability. In particular, dedicated
busbar, full fault/disconnection/energy, route-integrated cable and complete
mounting/assembly reference decisions are missing.

## Manufacturer data and usage rights

**Approved manufacturer sample: none. Data rights owner/authorization: not supplied.**
The [source register](../../backend/tests/fixtures/engineering_reference/sources.json)
records candidate publishers and locators, not licenses, permissions or archived
source hashes. Local JSON hashes authenticate this packet's bytes only. Public
access and citation do not establish access/usage/redistribution permission.
No manufacturer was contacted or represented as granting permission in this task.

| Candidate data | Current evidence | Blocked usage/capability |
| --- | --- | --- |
| Schneider Electric S01–S05/S08 guidance/examples | Publisher URLs and locators; two example revision locators in the source register. | No recorded authorized usage scope or adopted table editions. Treat as review references; no approved production table/catalog extraction, packaging or authoritative values. M01–M05 remain blocked as above. |
| Phoenix Contact S06, UT 4 / part 3044102 | Candidate terminal connection/rail sample and source URL; no approved immutable product dataset or permission. | M06/M07 product selection and distribution of extracted data/CAD remain blocked pending both technical and rights decisions. This sample covers no full DB catalog. |
| Socomec S07, Application Guide 2017, printed pp.117–118 | Candidate passive example with documented source caution. | No permission/adoption decision or exact enclosure evidence for PanelFlow. M08 remains blocked; no coefficient transferred to other enclosures. |
| Existing `backend/app/data/components.json` and generic panel hardware | Prototype scalar ratings/geometry; hardware provenance expressly describes design assumptions. | No approved manufacturer sample, full product evidence or rights manifest established. Existing fixture IDs/CAD filenames cannot substitute for exact manufacturer part/revision or permission. |
| Standards, conductor tables, curves, internal busbars and complete enclosure assembly data | Required by the method/input matrix; no adopted licensed dataset supplied. | All dependent checks unavailable until approved sources and permitted uses are recorded. Missing fields stay missing. |

For each proposed sample the authorized owner must supply: their name, role and
authority; manufacturer/product/configuration; source edition/URL/locator and
permitted archived hash; license, grant or applicable terms with date and evidence;
permitted access/acquisition, extraction, storage, normalization/derivation,
display/export and distribution/packaging of data and CAD; attribution, audience,
duration and restrictions. Mark each use allowed or prohibited explicitly. A
license may provide permission if the authorized reviewer identifies it and
confirms its applicability; a separate manufacturer letter is not presumed
necessary or available. Sensitive grants may be referenced by controlled evidence
ID rather than copied into the repository.

The engineer must separately accept the exact sample's units, field completeness,
configuration and applicability. An approved terminal sample alone cannot unblock
protection, conductors, busbars or thermal. Later publication must pin an immutable
catalog version and preserve identities; it is not performed by this packet.

## Evidence baseline

Inspection baseline: branch `phase_4`, HEAD
`7f47b0fc123027af62c4342175144f9e3fd762c5`, with pre-existing uncommitted P4 work.
Hashes identify reviewed inputs from the working tree, not an assertion that HEAD
contains them. Source pages were not fetched or reverified in this attempt;
the source register records retrieval on 2026-11-17. Publisher authenticity,
currentness, rights and applicability remain unverified.

| Repository input | SHA-256 |
| --- | --- |
| `docs/engineering/db-methods.md` | `40d6125485f2af71cddc5a0314f67646f2c527f98e2391ee31d6f3feea081d53` |
| `docs/decisions/approved-electrical-semantics.md` | `5c1a0b87b47712b320dcd7142978e655ea2b7231a9b9e5961d52c0cc943d4fbe` |
| `backend/tests/fixtures/engineering_reference/README.md` | `31140830277de02358e3ac7dbd4921c7ec1c4a7eeb961258a05c75fbb8781e50` |
| `backend/tests/fixtures/engineering_reference/sources.json` | `0360370860d080ac3279f51a3850b124cf87835f1cc8f54ffff3f4b273956fdf` |
| `backend/tests/fixtures/engineering_reference/published-cases.json` | `68d54507bdb71dad13de22f1923a5c966eed5f89f6071989a590bc28c3ce8790` |
| `backend/tests/fixtures/engineering_reference/worked-cases.json` | `99a192b262e7779352a84a04dba8660f2b0e7850624b89cf5d946980c10e6fca` |
| `backend/tests/test_engineering_reference.py` | `73d384827646f29effc4515e173bc892a670ff3320b4fa6b94fdfc0315ccf118` |
| `backend/app/models/loads.py` | `302a9d11b7ebba19892d3309cf4fbf3e69108e6d623dfb1dfac15048924dca13` |
| `backend/app/services/calculation_engine.py` | `b512a044adb0dc97728c068b3e4f02fdd3f2a7a3a235636bd8b4057ebdec4f03` |
| `backend/app/services/component_selector.py` | `88793d757d436df35ca713ca2841f9d53dd078aa5ba7f27d305dfe1174dcf0f5` |
| `backend/app/data/components.json` | `4cc03290eb8ac6d7a4d7529e71aaf09a0072aaead03a5d9dc96fe1bab3132bbc` |

## Human decision record to complete

All entries below are **NOT SUPPLIED**. Blank decisions do not mean consent.
An approver must identify the exact baseline hashes and any attachment IDs; a
changed method/fixture/sample needs a new explicit disposition and retained prior
evidence. Keep engineering approval separate from data-rights approval.

| Engineering authority | Required entry |
| --- | --- |
| Reviewer identity, qualification, role and relevant scope of competence | NOT SUPPLIED |
| Decision/date and attributable signature or explicit signed evidence reference | NOT SUPPLIED |
| Approved supported DB cases, exclusions, jurisdiction/editions, numeric operating ranges | NOT SUPPLIED |
| M01–M08 individual approve/reject/blocked dispositions and required checks | NOT SUPPLIED |
| Input sources, assumptions/derivations allowed, uncertainty/margins, rounding and equality rules | NOT SUPPLIED |
| Independently calculated fixture answers, calculation provenance, hashes, per-output units/tolerances and missing-case dispositions | NOT SUPPLIED |
| Explicit exclusion of manufacturing/standards certification and separate D04 release review | NOT SUPPLIED |

| Data-rights authority | Required entry |
| --- | --- |
| Owner/reviewer name, role and authority to grant or confirm usage | NOT SUPPLIED |
| Exact sample manifest: product/configuration, edition, fields, units, source and hashes | NOT SUPPLIED |
| License/grant/terms evidence and scope for each intended use above | NOT SUPPLIED |
| Restrictions, attribution, audience, expiry and excluded material/capabilities | NOT SUPPLIED |
| Decision/date and attributable signature or explicit signed evidence reference | NOT SUPPLIED |

## Disposition and next evidence

| Blocker | Resolution evidence needed | Present disposition |
| --- | --- | --- |
| D03-E01 — named applicability/check approval | Qualified engineer completes the engineering authority record and each method/input disposition. | Pending; no approved DB cases or methods. |
| D03-E02 — independent numerical references | Signed independent worksheets, exact fixture hashes and approved per-output tolerances, including gaps listed above. | Pending; existing worksheets remain REVIEW_PENDING. |
| D03-D01 — access and usage rights | Authorized rights decision with terms/grant and explicit permitted uses for each source/sample. | Pending; no permission inferred. |
| D03-D02 — approved complete catalog evidence | Exact sample manifest and technical acceptance for each enabled capability; absent fields/cases explicitly blocked. | Pending; no approved sample. |

P4-T03 is **PARTIALLY_COMPLETED**: evidence preparation is complete; the required
human decisions and `engineering_review` are not complete. No approval, lifecycle
state or subsequent task execution follows from this document. The
[attempt report](../../planning/task_reports/P4-T03/attempt-01.md) records actual
checks and their limits. Obtain the missing authority records before asking the
lifecycle owner to assess this gate; unresolved protection and thermal methods
remain unavailable for reviewed engineering use.
