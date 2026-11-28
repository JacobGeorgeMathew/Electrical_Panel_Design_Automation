# Prototype DB engineering preview

P4-T04/P4-T05/P4-T06 continuation, 2026-11-18. The user authorized implementation
using engineering knowledge and web references. Qualified method/data approval
has not been supplied; [D03](../decisions/approved-db-methods-and-data.md) remains
unchanged. No signature, tolerance approval or manufacturer permission is inferred.

The software now executes bounded numeric screens, constrained feeder selection
and explicit functional topology/ERC. An individual `MET` result covers its named
predicates. Overall `engineering_status` is `VIOLATED` for known failures and
otherwise `UNRESOLVED`; `review_status` remains `PENDING_QUALIFIED_REVIEW`.
There is no request field that grants engineering approval.

## Access and contracts

Use `POST /api/projects/{project_id}/requirements/engineering-preview` through the
normal local API authorization. Its typed request/response is available in
`/docs`. The frontend helper `previewDBEngineering` uses the central API client's
authorization, normalized errors, timeout and cancellation behavior.

Request schema `db-preview-1` accepts an explicit LoadSchedule, supply phase count,
scenario ID, optional evidenced reserve, scoped calculation requests, per-feeder
constraints, exact manual catalog/version locks and optional functional topology.
The HTTP caller cannot supply a replacement catalog. The runtime resolves the
project and published catalog from PostgreSQL in one read session, closes that
session, then performs all arithmetic, selection, ERC and optional schematic work.
No requirements, document, lock/recovery version, revision, asset, job or database
catalog is written by this endpoint. It does not perform physical placement,
routing, generation acceptance, Publish or CAD export.

Scope M02 to the project ID, M03/M04 to feeder IDs. M05 identifies its conductor
subject and explicit route/connection/cable references. Values use stable input
IDs, explicit units and evidence IDs; snapshots have SHA-256 hashes. Full source
records and engineering applicability still require review. Evidence IDs identify
provenance supplied by the author, without authenticating its contents.

To obtain a topology preview, first inspect selection's stable component IDs.
Provide matching module instances pinned to the detached catalog and functional
ports referencing actual terminal IDs. Feeder IDs and phases must match the load
schedule and selected breakers. The endpoint rejects inconsistent cable-capacity,
product/version and protection/selection bases. A schematic is produced only when
the enumerated ERC predicates are `MET`; its wires project the CEM connections.

## Numeric methods and sources

Executable prototype method version: `0.2.0`; numeric rules:
`db-numeric-screens-1`. The initial proposed `0.1.0` registry remains separately
available for compatibility. `get_numeric_method` performs exact version lookup.
Records are immutable and explicitly `PROTOTYPE_REVIEW_PENDING`.

Primary publisher references were checked on 2026-11-18. Source revisions are
pinned in `NUMERIC_SOURCE_REVISIONS`; no rating tables or manufacturer catalog
dataset are imported from these pages.

| Method | Executed bounded checks / outputs | Reference and limitation |
| --- | --- | --- |
| M01 demand | Per-feeder current × individually evidenced demand factors; arithmetic per-phase magnitude envelope for one declared scenario; reserve reported separately. | [S01, revision 29478](https://www.electrical-installation.org/enw/index.php?title=Estimation_of_actual_maximum_kVA_demand&oldid=29478). No universal diversity factor is adopted. This is a conservative magnitude envelope, not an exact unbalanced phasor solution. |
| M02 busbar | Supplied assembly/configuration match; voltage and frequency; explicit current derating, neutral duty, RMS withstand at the exact supplied duration and peak duty. | [D03 proposal](../decisions/approved-db-methods-and-data.md). Product comparisons are prototype predicates; no generic 125% margin or extrapolation of busway tables to internal bars. Full assembly applicability remains pending. |
| M03 fixed breaker | Current coordination, conventional trip, voltage-specific interruption, frequency/protected-pole basis, supplied trip time at the declared minimum fault current, permitted time and fault-energy withstand. | [S03, revision 29756](https://www.electrical-installation.org/enw/index.php?title=Practical_values_for_a_protective_scheme&oldid=29756). Time/energy/limit values require exact externally evidenced device and cable versions. No curve interpolation, cascading, selectivity or adjustable-trip method. |
| M04 cable | Supplied table-row capacity × explicit temperature/grouping factors; continuous-current and supplied fault-energy comparisons. | [S04, revision 29541](https://www.electrical-installation.org/enw/index.php?title=General_method_for_cable_sizing&oldid=29541). No table, correction factor, material constant or current-density substitute is invented. The caller must evidence the exact installation/table applicability. |
| M05 voltage drop | Supplied one-way route mm converted to m plus explicit external/service allowances; either supplied R/X/PF or an explicit matching V/A/km coefficient; cable/total V and total percent. | [S05, revision 29653](https://www.electrical-installation.org/enw/index.php?title=Calculation_of_voltage_drop_in_steady_load_conditions&oldid=29653). R/X uses the 1P loop or balanced 3P convention and its matching LN/LL voltage. No default length, resistance, PF or project limit. |

Single-supply radial AC DBs and sinusoidal steady-state calculations are the
implemented boundary. Unsupported archetypes/topologies, wrong voltage references,
unknown versions, malformed evidence references and nonfinite/incorrectly typed
values are rejected. Missing data or unmatched applicability remains unresolved.
Established predicate failures take precedence over missing-data status. Comparisons
use unrounded values; fixture tolerances do not relax electrical limits.

The publisher example's 5 V cable / 15 V total / 3.75% result is independently
checked against the pre-existing reference fixture. The shared frontend fixture
uses a synthetic equality limit of 3.75%, not the publisher's project limit or an
approved PanelFlow limit. Test worksheets and reference tolerances remain unsigned.

## Constrained catalog selection

Algorithm `db-constrained-selection-1` operates per stable feeder identity and
phase assignment. It requires supplied cable capacity, prospective fault level,
applied voltage/frequency and exact component-version records. Hard current, pole,
conventional-trip, interruption, voltage, frequency and availability screens run
before preferences. Among admissible candidates, explicit preference, rating,
width and catalog ID produce deterministic order. The report includes all
admissible candidates, rejected/unresolved reasons, exact pins, hashes and rationale.

Exact manual locks survive when admissible. An infeasible or stale lock produces
an explicit failure/unresolved result and retains alternatives without silently
choosing one. `selected_components` refuses nonfeasible reports or changed catalog
bytes with structured errors. Neither a first catalog row nor a legacy scalar
breaking rating supplies missing engineering evidence.

Catalog component `specification.db_engineering` must contain:

```json
{
  "schema_version": "1.0.0",
  "device_class": "FIXED_CIRCUIT_BREAKER",
  "available": true,
  "availability_evidence_id": "stock-record-id",
  "voltage_v": 230,
  "frequency_hz": 50,
  "i2_a": 23.2,
  "breaking_ka": 10,
  "evidence_ids": ["stock-record-id", "product-record-id"]
}
```

This is a synthetic contract example, not a product recommendation or source of
ratings. Existing catalog fixtures lack this record and remain unresolved in the
new selector. No manufacturer sample, stock status, rights manifest or published
catalog data was fabricated or seeded. Matching these screens does not establish
full disconnection, coordination, cable/assembly duty or qualified review.

## Functional graph, netlist and ERC

`db-functional-1` binds source, incomer, phase/neutral/PE bars, individual feeder
breakers and outlets, plus an optional SPD, to exact component/version/terminal
IDs. Each module port has an explicit phase/N/PE role and line/load side; bar
output ports may identify a circuit. A single-phase LN feeder requires a neutral.
Each feeder owns a distinct breaker and outlet. A real supplied interface
component provides PE; no virtual earth-stud evidence is invented.

Stable physical-conductor IDs are distinct from shared net IDs. Branch addition,
name/rating edits and input ordering do not allocate replacement identities for
unchanged functional roles. Explicit conductor section/material inputs and
per-connection overrides retain source evidence and connection references.

`db-erc-1` / `db-terminal-path-rules-1` reuses the existing terminal-closure
projection. Only evidenced permanent bar/terminal groups establish equivalence.
Breaker transfer edges are separately used for energization/protection traversal;
they never merge line/load equipotential nets. ERC checks dangling terminals,
phase/N/PE separation, permanent source-to-outlet PE/N continuity, exact clamp
conductor count/material/section ranges and required incomer/feeder protection
paths, including bypasses. Every issue has source and requirement references.

Clamp checks cover the supplied count/section/material configuration. They do not
establish terminal current, ferrule/torque, touch safety, mounting or insulation
verification. Topological protection checks do not establish fault clearing;
M03 remains separate. Missing configuration evidence stays unresolved. No other
panel archetype, PEN/N–PE bond, alternate supply or bridge inference is enabled.

## Compatibility and pending review

The legacy no-schedule example pipeline remains available. Its rated-capacity
arithmetic is labelled `CALCULATED`; fixed-factor sizing/drop/thermal estimates
are `UNRESOLVED` with an explicit prototype note. Its repeating demonstration
feeder mix is retained for historical compatibility and is not used by the new
load-aware preview. Existing approved-publication guards remain in effect.

Calculation-stage version advanced to `db-calculations-3` to invalidate cached
legacy annotations. Existing saved revisions are read unchanged. Numeric values,
geometry, routing, constraints, schematic, BOM, CAD and generator versions remain
unchanged in the legacy fixtures; only CEM calculation annotations and corresponding
package hashes changed. Baseline updates were verified by reversing those exact
annotations and reproducing both prior hashes before applying patches.

Qualified applicability, independent signed tolerances/fixtures, product data
rights and complete real catalog/installation evidence remain outstanding. This
preview does not publish reviewed engineering or establish manufacturing or
standards compliance. See the preserved initial attempt and continuation evidence
under `planning/task_reports/P4-T04/` for executed checks and acceptance limits.
