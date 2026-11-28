# Versioned catalog engineering evidence

P4-T07 adds optional `component_versions.engineering_contract` in additive migration
`0009_engineering_catalog`. The Pydantic contract is
[`catalog_engineering.py`](../../backend/app/models/catalog_engineering.py); the
matching frontend contract is
[`catalogEngineering.ts`](../../frontend/src/types/catalogEngineering.ts).

The payload belongs to the exact component version already pinned by engineering
revisions. It has no independently moving “latest” reference. New evidence requires
a new component version, retaining existing logical component/terminal identities.
Existing published versions, their nominal columns, snapshots and assets are not
backfilled or rewritten. Engine/generator pins do not change: this task supplies
catalog contracts without changing selection, calculations, routing or geometry.

## Missing data, units and scope

A null payload means no engineering contract was supplied. Null sections mean
unknown, not inapplicable. Individual values use `MISSING` with null, `UNVERIFIED`
with a supplied value and evidence, or `REVIEWED` with a supplied value and reviewed
source evidence. Zero heat loss and zero position coordinates are real supplied
numbers; absence never becomes zero. Empty rating/permission lists are rejected;
an empty terminal inventory declares no terminals and must match the version.

Only canonical units are accepted: mm, mm2, A, degC, W and deg. Convert source
quantities explicitly before entry; recording `cm`, `m`, `kA`, `kW` or `rad` in
these fields fails validation. Values must be finite; lengths, areas and capacities
are positive, heat loss is nonnegative, conductor counts are positive integers,
and terminal section ranges cannot be reversed. Unknown schema versions and
extra fields fail validation.

The contract records:

- Conductor material/construction/insulation, section, outside diameter, minimum
  bend radius and bend conditions, plus ampacity rows with ambient/conductor
  temperatures, installation, loaded-conductor count and applicability conditions.
- Terminal IDs, component-local positions in mm and exact capacity combinations:
  material, conductor class, termination, count, per-conductor section range,
  current and conditions. A position supplies no electrical equivalence or capacity.
- Permitted mounting codes with exact interface/conditions and explicit permitted
  local Euler orientations in degrees, using XYZ rotation order. Positions/orientations
  must be transformed by the existing component/PDM placement conventions before
  use in enclosure coordinates.
- Heat-loss rows with W, per-pole/device/assembly basis, reference current, ambient
  temperature and applicability conditions. These records implement no thermal
  method, interpolation, correction factor, certification or release permission.

## Review boundary and persistence

Every supplied value references declared evidence IDs. Reviewed values require all
referenced sources to have a locator, SHA-256, usage-permission reference and an
attributable human review record (reviewer, timezone-aware date, decision reference
and scope). `LEGACY_NOMINAL` evidence cannot acquire a review record, and merely
changing a nominal value's state to `REVIEWED` fails. Duplicate evidence, terminal
and mounting IDs and unknown evidence references fail validation.

These checks establish software consistency of recorded evidence. They cannot
authenticate a human, establish data rights or approve engineering applicability.
The [D03 review packet](../decisions/approved-db-methods-and-data.md) still records
deferred engineering/data authority; no real reviewed dataset is supplied here.
The shared JSON fixture is synthetic and unreviewed. Tests that construct review
records identify their reviewers/decisions as synthetic test metadata only.

Runtime SQLAlchemy component-version inserts validate the payload through the
existing application engine guards, including batch and named-bind inserts.
Expressions and INSERT-from-SELECT are refused for this authoring boundary.
Updates/deletes remain prohibited by the existing append-only catalog guards.
Catalog reads validate payloads and match terminal IDs and mounting permissions
against children of that exact version, returning a structured integrity error on
mismatch. `CatalogRepository.engineering_contract(version_id)` reads historical
pins directly; the existing catalog views expose optional typed evidence.

As with existing publication guards, this is application enforcement, not database
authorization. The SQL constraint checks only the nullable object/schema envelope;
privileged raw SQL/admin connections bypass deep Pydantic validation. Deployment
roles must deny arbitrary catalog writes as described in
[revision integrity](REVISION_INTEGRITY.md). The explicit P4-T08 importer described
below validates payloads before opening its short, atomic write transaction.
There is no catalog mutation HTTP endpoint.

## Bounded import and quality audit (P4-T08)

The user confirmed on 2026-11-28 that development must continue with synthetic
data while the actual catalog and qualified reviewer remain unavailable. Existing
repository catalogs remain prototype fixtures. No D03 decision or human signature
is invented. The
[catalog_reviewed fixtures](../../backend/tests/fixtures/catalog_reviewed/README.md)
contain a schema-valid, incomplete **synthetic pending packet**, with null approval;
it cannot be imported as reviewed data. Tests fabricate clearly identified review
metadata only in temporary packets to exercise software consistency rules.

From `backend/`, after an intended database setup/upgrade and with private database
configuration, the administrative commands are:

```sh
.venv/bin/python -m app.persistence.manage import-reviewed-catalog --sample /path/to/approved-sample.json
.venv/bin/python -m app.persistence.manage audit-catalog
```

No sample is selected by default. `import-legacy` and `import-panel-hardware` retain
their existing behavior; reviewed import never invokes them. There is no automatic
runtime promotion, catalog selection change, geometry generation or regeneration.

[`ReviewedCatalogSample`](../../backend/app/persistence/import_reviewed.py) accepts
at most 100 uniquely coded records with explicit increasing component version
numbers. It requires engineering and data-rights review records bound to the
exact normalized record hashes, identical evidence definitions for shared source
IDs, and an exact inventory of local source files. Sources require locators,
SHA-256 hashes of their actual bytes and usage-permission references. Absolute
paths and directory/symlink escapes are rejected. `LEGACY_NOMINAL` evidence cannot
enter this reviewed path. These checks do not authenticate reviewers or permissions;
the operator must establish that authority independently before supplying a packet.

Geometry dimensions use evidence-bearing canonical mm. Missing geometry and
terminal positions stay null; absent engineering sections stay unknown. Supplied
UNVERIFIED values remain UNVERIFIED even in an approved sample. Conditional
terminal capacities, ampacities, orientations and heat losses stay in the exact
engineering contract; they are not flattened into unconditional nominal ratings,
thermal scalars or clamp permissions. Terminal kind is explicitly `UNSPECIFIED`.
No manufacturer/product identity, CAD asset or electrical duty is inferred.

The importer appends component versions and exact-version terminal/mounting
children, retaining the complete normalized packet in immutable provenance.
It serializes its own administrative imports with a transaction advisory lock.
Reimport verifies the existing manifest, version fields and children and returns
unchanged counts. Reusing a sample ID with changed evidence, colliding with an
existing version or trying to backfill an earlier version fails atomically. New
evidence requires a new sample ID and higher version number. Existing component
names/categories/kinds must match; logical IDs, historical pins and snapshots are
never rewritten. Privileged SQL bypass remains the deployment boundary above.

[`catalog_quality.py`](../../backend/app/persistence/catalog_quality.py) reads all
published versions, including historical ones, from raw persisted columns. It
reports component code, exact version ID/number, field path and MISSING, UNVERIFIED
or INVALID state for geometry, conductor properties/limits, individual terminal
positions/capacities, mounting/orientation and thermal evidence. It also checks
the stored import manifest/version binding and engineering child references.
Zero reviewed loss and zero position coordinates are supplied data, not missing
values. The audit closes its read transaction before analyzing materialized data
and never writes or fills missing fields. `audit-catalog` emits JSON and exits 1
when any finding exists (including historical prototype data), otherwise 0.
An empty finding list establishes contract completeness only; it does not prove
engineering applicability, standards compliance or release eligibility.

## Upgrade and checks

Apply upgrades only as an intended setup/upgrade action, with a backup for valuable
data. Runtime readiness now expects `0009_engineering_catalog`. Do not apply an
upgrade to a development database merely to validate this change.

Mappings were regenerated using `.venv/bin/python -m tools.build_schema_models`
from `backend/`, with private connection configuration pointing to a placeholder
database name. The tool itself creates/removes its unique `panel_schema_build_*`
database; the frozen SQL baseline, seed payloads and baseline manifest are preserved.

Contract tests share
[`catalog-engineering-v1.json`](../../frontend/src/types/fixtures/catalog-engineering-v1.json)
between Pydantic and TypeScript. PostgreSQL tests use only fixture-owned disposable
databases to verify old-version preservation, rejected updates/deletes, input
validation, legacy null behavior and migrated mapping compatibility. See the
task's attempt report for actual commands/results; this document does not grant
human task acceptance or claim a reviewed electrical catalog.
