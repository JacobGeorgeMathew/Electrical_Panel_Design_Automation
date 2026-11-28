# DB method registry specification and review cases

Status: proposed specification, 2026-11-17, P4-T01/P4-T02. No replacement
engineering method is approved or enabled by this document. Scope is a prototype
Distribution Board (DB). Qualified applicability and fixture review remain pending.

## Implemented input contract

`backend/app/models/loads.py` and `frontend/src/types/loads.ts` define the opt-in
`load_schedule` requirement, schema `1.0.0`. It lives inside a RequirementItem's
value, so existing requirement/document/recovery/package snapshots can retain it
without a database migration or a new CEM geometry field. The existing CEM
`LoadItem` projection is unchanged and is not a substitute for this input evidence.

Feeder and load IDs are opaque, unique within their respective schedule namespaces,
and allocated once. Renaming or reordering never allocates IDs. A load belongs to
one feeder by containment. Every nonmissing input references entries in the same
evidence registry. Evidence records identify a user statement, document/locator,
method, or legacy default; a reference is not proof of authenticity or approval.
`DERIVED` evidence must identify the derivation and inputs in its reference/locator;
this version does not execute or verify that derivation.

| Input | Stored unit / semantics | Draft constraints |
| --- | --- | --- |
| connected_current | A RMS per line; balanced three-phase entry means this current in each line | finite, >= 0; no conversion from unknown kW, voltage or efficiency |
| demand_factor | `1`, fraction applied to this load's connected current | finite, 0..1; it is not a group diversity or assembly RDF |
| power_factor | `1`, displacement factor for future sinusoidal methods | finite, 0..1; zero blocks calculation readiness |
| phase_assignment | L1, L2, L3, BALANCED_3P | missing permitted; single-phase supply permits L1 only |
| ambient_temperature | degC, external design ambient | finite, >= -273.15; method-specific bounds apply later |
| altitude | m above sea level | finite, >= 0; no automatic altitude derating |
| installation_method | source-described conductor/enclosure installation | missing permitted; free text does not select a rating table |

States are CONFIRMED (author asserts value), ASSUMED (explicit provisional value),
MISSING (null), DERIVED (value plus derivation evidence). Nonmissing values need
evidence. Boolean/string numeric coercion, NaN/infinity, wrong units, duplicate IDs,
unknown evidence, unknown fields and unsupported schema versions are rejected.
The finite structural bounds are not electrical applicability approval.

Save permits incomplete schedules through the versioned document Save, and through
legacy project create/update when the other questionnaire fields are valid.
Validation marks an incomplete schedule invalid for calculation; count mismatch,
empty feeders/loads and missing environment remain actionable draft issues.
Malformed structures are rejected. Generation revalidates independently of a
client-supplied `is_valid`. Direct CalculationEngine calls also enforce the guard.
Even a complete schedule returns `LOAD_METHOD_UNAVAILABLE`: reviewed load-driven
calculation and selection belong to subsequent tasks and the repeated legacy
breaker pattern must not consume actual load intent silently.

Absent `load_schedule` preserves legacy DB behavior, with an explicit validation
warning and questionnaire explanation. There is no default load schedule, current,
phase, demand factor or environment. The application-owned schedule field is
additive to published questionnaire templates; it is stored as a requirement value
with its own nested evidence, not as a fictitious database question answer. Existing
published templates and snapshots are unchanged. Requirements/calculations stage
algorithm versions advance to `db-requirements-2` / `db-calculations-2` to invalidate
cached results under the extended contract. Geometry/generator pins stay unchanged
because legacy generated geometry and numerical results are unchanged.

## Inventory of current assumptions

Verified against executable source, not historical planning notes:

| Location | Current rule / limitation | Proposed successor |
| --- | --- | --- |
| `services/calculation_engine.py` | Default 415 V, 3 phases, 250 A incomer, 12 feeders, 20% reserve; local PF 0.85 is unused. Capacity from rated incomer is not actual demand. | M01; retain rated capacity as a separate quantity |
| same | Design current = incomer × 0.75 × (1 + spare fraction); the 0.75 is a prototype assumption. | M01; reserve separate from simultaneous demand |
| same | Busbar minimum = 1.25 × incomer, rounded to whole A. | M02; no universal 125% margin |
| same | Average feeder = 0.8 × incomer / max(1, feeder count). | M01/M03 per feeder |
| same | Cable area = incomer / 2.2 A/mm²; comment also mentions 2.5. | M04; density is not ampacity |
| same | Voltage drop uses 15 m equivalent run, fixed 0.193 ohm/km (nominal 95 mm² Cu), no reactance/PF/temperature, and 3% warning threshold. | M05; distinguish actual internal and external lengths |
| same | Heat estimate = 35 + 15 + 2.5 × feeders W. | M08 |
| `services/component_selector.py` | Incomer needs >=25 kA independent of supplied fault data. Outgoing ratings repeat odd 16 A 1P, even 32 A 1P, each fourth 40 A 3P when 3-phase. This ignores load demand. | M03 |
| same / `data/components.json` | Fixed terminal products/counts and 24-way bars; scalar dimensions/rating/heat_loss and terminal coordinates provide no complete engineering envelope. | M06/M07/M08 |
| `services/questionnaire_choices.py` | Suggestions sum the repeated breaker ratings by phase, apply 0.75 and reserve; choices reflect catalog/router support, not reviewed load capacity. | M01/M03; recommendations require load evidence |
| `algorithms/duct_routing.py` | Uses actual waypoint length in mm, rounded to 0.1 mm; generic outside diameters 6 mm main, 3 mm other power, 4 mm N/PE unless supplied. No validated conductor area/ampacity follows from these diameters. | M04/M05/M06; keep connected unobstructed ducts mandatory |
| `services/enclosure_engine.py` | Width max(500 mm, total width ×0.45); height 700/900/1100 mm at 800/1400 mm width sums. Comment's 30% rail margin is not implemented arithmetic. Requires catalog max dissipation and default <=0.45 W/L. | M07/M08 |
| `services/orchestrator.py`, `stages/physical.py` | Physical enclosure selection uses sum of selected catalog heat_loss, not CALC_007; saved physical validation policy controls density/clearances. | M08; reconcile distinct thermal totals explicitly |

All backend paths above are relative to `backend/app/`. Historical generated
revisions remain immutable. No limit is relaxed here to obtain a feasible layout.

## Proposed registry and bounded methods

Each future immutable method record must contain: method ID/version; status
PROPOSED/REVIEWED/RETIRED; archetype and topology bounds; named inputs with units,
required states/evidence, ranges and table edition; deterministic steps/rounding;
named outputs and dependencies by stable ID; source/locator/hash; unsupported
conditions; reference cases; reviewer identity, qualification, decision/date and
applicability limits. Review records must be separate from agent authorship.
Results must pin method, input snapshot, catalog versions, policy and evidence.

Missing required input, absent product/table evidence, stale pins, unreviewed
method, or unsupported condition yields UNRESOLVED, never a default PASS.
Known violated criteria yield FAIL. Unsupported applicability must not be inferred
as N/A. Compare unrounded values; round only displayed output. Cases specify
tolerances, never a tolerance that permits a failed physical constraint.

| ID / proposal | Units, inputs and proposed range | Required data/source | Unsupported conditions and output |
| --- | --- | --- | --- |
| M01 — per-phase demand envelope | A RMS inputs >=0; dimensionless individual demand 0..1; explicit L1/L2/L3/balanced allocation; reserve 0..0.5 separately | Complete current-based schedule, time/scenario basis and reviewed author factors. Sum each scenario's per-line demand, then record phase maxima. S01 motivates load-specific factors; it supplies no universal factor. | Reject unknown phase, unspecified simultaneity, unbalanced multiphase loads, harmonics, generation/export or motor starting. Outputs A per feeder/phase plus separate reserve allowance; no automatic 0.75. |
| M02 — busbar compatibility | A, V, Hz, degC, m, kA RMS, kA peak, s; all within exact product envelope | Explicit load envelope, assembly arrangement, neutral duty, Icw/duration and Ipk; product derating/verification evidence. S02 is background for product-specific selection; internal DB bars require their own assembly evidence. | No extrapolation of busway tables to bare internal bars; unknown supports, harmonics or fault duty unresolved. Output candidate match/reject with evidence, not inferred copper cross-section. |
| M03 — protection screening | Ib/In/Iz/I2 in A, prospective faults kA, trip duration s; >0 except zero-load Ib; bounded fixed LV radial DB at documented AC voltage/frequency | Require Ib <= In <= Iz, I2 <= 1.45 Iz where applicable to approved device class; voltage-specific interruption rating >= prospective fault, and reviewed disconnection/energy evidence. S03/S04. | No cascading/selectivity claims, alternative supplies, adjustable trip interpolation, unknown earthing/fault inputs or motor start curves. Output individual predicates; current inequality alone cannot pass protection. |
| M04 — conductor selection | Area mm² >0, corrected capacity A >0, factors >0..1, temperature/installation restricted to approved table rows | Material, insulation, number loaded, installation table, grouping, temperature, termination temperature and fault energy. Correct a table capacity with sourced factors; choose among pinned sections. S04. | No current-density substitution, guessed factors, parallel cables, buried/solar/harmonic cases or interpolation outside adopted rows. Output section and Iz, with thermal/fault limits still checked. |
| M05 — route-based voltage drop | One-way m >=0; A >=0, V >0, ohm/km >=0, PF >0..1; sinusoidal 1P or balanced 3P at approved frequency | PDM route mm /1000 plus explicit external/service allowances; operating-temperature R and X, voltage reference, upstream drop and user-approved limit. S05. | No 15 m default, no reuse of resistance for a different section, no transient/unbalanced/harmonic calculation. Output V and % with correct 1P loop/3P convention. |
| M06 — termination compatibility | Conductor count integer >=1; area mm², current A, voltage V; exact listed conductor/ferrule combinations only | Product connection table, material/class, lug/ferrule type, count per clamping point, strip length mm, torque N·m, bridge current and voltage rating. S06 demonstrates distinct limits per connection configuration. | Do not treat summed section or geometric coincidence as permission for multiple wires. Missing lug/terminal evidence unresolved. Output per-clamp predicates tied to terminal and connection IDs. |
| M07 — mounting/assembly compatibility | Enclosure mm; load kg/N and torque N·m where supplied; catalog-specific rail/support and clearance ranges | Exact rail profile, hole pattern, orientation, device derating/clearances, retainers/support pitch, connection approach and insulation envelopes. S06 supplies example rail-specific data; actual candidates need their own drawings. | Unknown mounting pattern/support evidence unresolved; no footprint-only claim of buildability. Output product compatibility and physical violations under saved PDM policy. |
| M08 — loss budget and bounded temperature screen | W >=0, A >=0, ohm >=0, effective area m² >0, heat coefficient W/(m² K)>0; temperature degC within product/test range | Sum evidenced device/connection/conductor losses without double counting. Use product loss curves; I²R only for justified resistance/current. A sealed passive enclosure screen may use deltaT=Q/(kA) with evidenced k/A and exposure; S07. | No universal W/L temperature approval; ventilation, solar exposure, hotspots, mixed coefficients or unknown surfaces require another reviewed method. Output loss ledger W and bounded estimated degC; separate assembly temperature-rise verification required. |

## Catalog evidence requirements

These are proposed logical fields, not a schema migration. Publish reviewed
versioned evidence before enabling a method. Every item needs product identity,
manufacturer/part revision, document edition/locator/hash, units and applicability
bounds. `components.json` is a prototype fixture, not a verified product catalog.

| Check | Required catalog fields beyond current scalar ratings/geometry |
| --- | --- |
| protection (M03) | rated operating voltage/frequency; device class; number/protected/switched poles; In/Ir settings A; I2 basis; time-current curve with tolerances; Icu/Ics or applicable breaking rating at voltage kA; let-through I²t A²s/peak kA; temperature/altitude corrections; coordination evidence if requested |
| conductor (M04/M05) | material/class; mm²; insulation and allowed conductor/termination degC; reference ampacity A with table/method/loaded-conductor configuration; valid correction rows; R ohm/km at stated degC, X ohm/km at frequency/formation; diameter mm; minimum bend radius mm or documented multiplier; fault constant k and its units/bounds |
| busbar (M02) | assembled system identity; In A at ambient/configuration; neutral duty; voltage/insulation; support type and maximum span mm; Icw kA/duration s and Ipk kA; derating curves; assembly verification reference |
| terminal/lug (M06) | stable clamping-point identity; conductor-count and material/class combinations; separate rigid/flexible/ferrule/twin-ferrule ranges mm²; current A per applicable section/configuration; bridges and internal groups; voltage V; strip mm; torque N·m; approach/bend envelope; permitted accessories |
| mounting (M07) | exact rail profile, device height above each rail mm; plate hole pattern/datum; fasteners and tightening; allowed orientation; support spacing and end stops; service/terminal clearance envelopes mm; loading limits and insulation distances at declared voltage/pollution conditions |
| heat loss (M08) | per-pole/device/assembly W and measurement current/temperature; current-dependent loss curve and validity; contact/conductor R with temperature basis; enclosure material, effective exposed area m², installation adjacency, tested dissipation W versus internal/external degC, ventilation details and sensitive-device internal temperature limits |

Missing fields remain missing; a geometric terminal coordinate does not imply
capacity, and a scalar `breaking_capacity` does not identify Icu/Ics or its voltage.
Changing these contracts later must preserve terminal/connection IDs and publish
new catalog versions. PDM route geometry supplies length, never a guessed cable
section. Physical violation lists, including warnings, must remain empty for
generation under the saved validation policy.

## Worked cases and approval

The files in `backend/tests/fixtures/engineering_reference/` are review inputs:

- `sources.json` identifies independent publishers and precise locators.
- `published-cases.json` records a small set of externally supplied numerical
  results and connection limits, independent of PanelFlow's implementation.
- `worked-cases.json` contains agent-prepared normal, equality-boundary and
  infeasible worksheets for proposed predicates, with arithmetic and units.
- `README.md` records origin, exclusions and a blank review protocol.

These are separate from `fixtures/design_baselines/`, whose generated observations
are regression expectations, not engineering authorities. New reference tests
must not call CalculationEngine to produce expected values. The present tests
check fixture integrity and independent arithmetic only; no proposed method is
implemented by the tests. The shared frontend load fixture is synthetic contract
data and is also not an engineering oracle.

Publisher anchors establish external numerical provenance for the recorded
examples. They do not provide a qualified review of PanelFlow's applicability,
synthetic worksheet inputs or proposed registry. Every local reviewer/signature
field is null. **P4-T02 criterion 2 remains unverified for the complete case set**
until an independent qualified reviewer checks the worksheets and sources and
records their decision. No person is represented as having reviewed these files.

The three synthetic cases are bounded screens, not complete feasible/infeasible
panel designs. Positive predicates leave omitted protection, PE/neutral,
insulation, temperature-rise and assembly obligations UNRESOLVED. An equality
case never permits an epsilon excess; presentation rounding cannot change the
predicate. Unsupported or missing catalog data is tested separately as unresolved.

## Sources and decisions

Sources consulted 2026-11-17. The following are publisher guidance/product data;
licensed standards editions and jurisdictional applicability require human review.

| ID | Independent source and locator | Intended use |
| --- | --- | --- |
| S01 | [Schneider Electric, estimation of actual maximum kVA demand](https://www.electrical-installation.org/enwiki/Estimation_of_actual_maximum_kVA_demand), utilization/coincidence sections | M01 terminology and need for load-specific evidence |
| S02 | [Schneider Electric, sizing of busbar trunking systems](https://www.electrical-installation.org/enwiki/Sizing_of_busbar_trunking_systems_%28busways%29), rated current/ambient sections | M02 background only; not internal DB bar applicability |
| S03 | [Schneider Electric, practical values for a protective scheme](https://www.electrical-installation.org/enwiki/Practical_values_for_a_protective_scheme), circuit-breaker section; [overcurrent protection principles](https://www.electrical-installation.org/enwiki/Overcurrent_protection_principles) | M03 screening and separate fault protection obligations |
| S04 | [Schneider Electric, general method for cable sizing](https://www.electrical-installation.org/enwiki/General_method_for_cable_sizing), correction factors, Figures G12/G16 | M04 sourced-factor approach; no universal internal-wire rating |
| S05 | [Schneider Electric, steady-load voltage drop](https://www.electrical-installation.org/enwiki/Calculation_of_voltage_drop_in_steady_load_conditions), Example 1/Figure G31, revision 29653 | M05 independent 5 V cable / 15 V total / 3.75% example |
| S06 | [Phoenix Contact UT 4, part 3044102](https://www.phoenixcontact.com/en-us/products/feed-through-terminal-block-ut-4-3044102), Connection data / Dimensions / Mounting | M06/M07 independent product-specific connection/rail limits; no substitution into current catalog |
| S07 | [Socomec Application Guide 2017](https://emea.socomec.com/sites/default/files/2024-02/URI_ELECTRICAL-INSTALLATION-GUIDE_2017-01_DCG112053i_EN-i.pdf), printed pp.117–118, Enclosures/Thermal effects | M08 simple passive heat balance and independent cubicle example |
| S08 | [Schneider Electric, worked cable calculation](https://www.electrical-installation.org/enwiki/Worked_example_of_cable_calculation), Dimensioning circuit C7, revision 29557 | Independent approximately 238 A example at specified load/voltage/PF; cable applicability is separate |

Decisions: keep the existing current-based draft contract narrow; do not invent kW,
efficiency, fault levels, earthing, conductor tables, environment or source evidence.
Fields not yet modeled remain required future method inputs, not implicit values.
P0-T08's academic documentation acceptance does not approve P4 calculations; see
`docs/decisions/approved-electrical-semantics.md`. P1-T11 supplies working-document
contracts, not load-method authority. No lifecycle or approval state is changed.
