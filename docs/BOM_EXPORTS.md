# Frozen BOM exports

The read-only endpoints require an explicit saved revision:

- `GET /api/projects/{project_id}/revisions/{revision_id}/bom.csv`
- `GET /api/projects/{project_id}/revisions/{revision_id}/parts-schedule`

They use the existing local peer/host/origin boundary and project ownership check.
As with other GET routes, local read-only downloads do not require a session
token; the existing session requirement applies to mutations.
The revision reader verifies the publication bundle before rendering, after
closing its database read transaction. Neither endpoint queries today's catalog,
generates geometry, publishes a revision nor writes an artifact. Downloads are
rendered on demand; no managed storage format or database migration is added.
Missing legacy BOM snapshots return `REVISION_OUTPUT_MISSING` (409), rather than
reconstructing an original BOM with current software.

CSV preserves saved row order, stable component IDs and quantities. It does not
group rows or add totals. Sum quantities by unit; cuts also retain
`cut_length_mm`. `stored_bom_row_json` retains every original field, including
ratings. Version references come from frozen CEM/PDM and publication pins, with
`INCOMPLETE` marking absent component versions. Conflicting version references,
duplicate IDs, invalid quantities and oversized documents fail with a redacted
`BOM_EXPORT_INVALID` (409). Limits are 10,000 combined BOM/CAD rows and 16 MiB of
input JSON or output CSV. These are document export limits, independent of package
import limits.

The JSON parts schedule contains `engineering_bom` rows, full publication pins,
revision/output/BOM hashes, saved validation errors and policy, and a separate
`display_only_parts` collection from saved CAD primitives. Those primitives are
display representations, possibly multiple bodies per engineering item; they
are excluded from procurement quantities. No extra hardware or wires are inferred
when absent from the stored BOM. Each engineering row contains the exact
`stored_bom_row`, version IDs, a reference to its frozen CEM/PDM source, and any
saved engineering catalog contract (including source evidence).

CSV is UTF-8 with CRLF records and standard quoting for commas, quotes and
embedded newlines. Formula-like cells are prefixed with an apostrophe, including
formula markers after leading ASCII whitespace/controls or a BOM. Original values
remain in JSON fields and the JSON schedule. Importers needing exact arbitrary
IDs should use those JSON values, rather than treating spreadsheet-escaped text
as a new identity. A fixed attachment filename prevents request text entering
download headers.
Revision ID, BOM digest, physical validation status and the export's explicit
non-approval status also appear in `X-Panel-*` CSV response headers, including
when a saved BOM contains no rows.

Validation status reports `NO_RECORDED_VIOLATIONS` or `VIOLATIONS` from saved
validation results, alongside saved CEM state. `engineering_approval` is always
`NOT_ESTABLISHED_BY_EXPORT`: a physical check result does not establish qualified
engineering approval. These are prototype DB schedules, not manufacturing or
standards certification. Current draft edits, current-revision selection and
engine compatibility flags are deliberately excluded from the document content,
so an old revision produces the same schedule after those states change.

The existing BOM workspace table remains a working-model view. These endpoints
provide the frozen export contract independently of that view.
