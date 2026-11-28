# Bounded catalog import fixtures

No real approved catalog sample is available. D03 records deferred engineering
and data-rights authority. `pending-sample.json` and `synthetic-source.txt` are
agent-authored software fixtures, with no manufacturer data or engineering
ratings. The packet's approval is null and the importer must reject it.

Tests construct explicitly synthetic review metadata and exact normalized record
hashes in temporary packets to exercise the import boundary. Such metadata is
never a qualified review or permission to import this fixture into an application
database. Existing `app/data/` legacy fixtures remain unchanged and available for
explicit tests/imports.

A future authorized packet must name a distinct sample ID, at most 100 exact
component records and explicit version numbers, source files contained within its
directory, and both engineering and data-rights review records. Approval binds
the complete normalized `CatalogRecord.model_dump(mode='json')` inventory via
the existing `content_hash` function. Source SHA-256 values hash actual file bytes.
Geometry uses evidence-bearing dimensions in mm; conductor, terminal, mounting
and thermal fields reuse `EngineeringCatalogContract`. Unknown fields stay null
or MISSING; UNVERIFIED values retain their state. Never copy synthetic signatures
or promote legacy nominal data to reviewed evidence.
