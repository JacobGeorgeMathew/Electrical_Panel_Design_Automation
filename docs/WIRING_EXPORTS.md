# Frozen wiring schedules

P5-T09 adds read-only downloads for a specific saved DB revision:

- `GET /api/projects/{project_id}/revisions/{revision_id}/wiring-schedule`
  returns terminal and connection schedules as JSON. Terminals use the composite
  identity `(component_id, terminal_id)`, include unused saved terminals and list
  their connection/route references. Connection rows carry conductor specification,
  lengths, allowance records, checks and readiness blockers.
- `GET /api/projects/{project_id}/revisions/{revision_id}/wire-cut.csv`
  returns one provisional cut-schedule row per connection/route pair. The CSV uses
  UTF-8, CRLF, standard quoting and the BOM exporter's formula-prefix escaping.
  JSON retains exact identities when CSV text requires spreadsheet escaping.

The existing project-owned revision reader verifies saved snapshots, output
manifests and assets, then closes the read transaction before rendering. The
renderer also checks the CEM/PDM hashes, output-manifest hash and revision root.
It never queries today's catalogs, sizes conductors, reroutes geometry or writes
artifacts. Current project state, catalog updates and version-drift flags do not
alter an old schedule. Missing output bundles require explicit compatibility
conversion; exports do not reconstruct them. Renderer limits are 10,000 combined
terminal/connection rows and 16 MiB input/output, with structured redacted errors.

Each connection must occur once in CEM nets, agree with any saved flattened
projection, and have exactly one PDM route with explicit matching `conductor_id`,
net, wire class and ordered terminal endpoints. Missing/duplicate/foreign
references fail the entire export. No inference from route names is allowed.
The exact legacy `PANEL_ROOT/EARTH_STUD` interface remains representable with an
unresolved virtual-anchor blocker; it establishes no real earth-stud geometry.

`routed_length_mm` preserves `WireRoute.length_mm` (the saved authoritative
polyline length). `preview_centerline_length_mm` separately preserves the sampled
fillet geometry length. Neither is a measured manufacturing wire length. Missing
or nonpositive lengths remain null with a blocker. An estimated preview insulation
diameter is never copied into CEM conductor sizing. Raw saved conductor catalog
data, terminal engineering contracts, version pins and wire checks remain
available for review; presence alone establishes no applicability approval.

## Recorded cut allowances

Existing revisions generally have no approved allowance. No default percentage,
service loop, stripping, ferrule or end allowance is invented. Both the allowance
and provisional cut length remain null until a complete recorded decision is
available in the frozen PDM at `construction.wiring_export`:

```json
{
  "schema_version": "1.0.0",
  "cut_allowances": [
    {
      "connection_id": "<saved CEM connection ID>",
      "route_id": "<saved PDM route ID>",
      "basis_sha256": "<digest of exact saved connection and route>",
      "basis": "ROUTED_POLYLINE_MM",
      "allowance_mm": 0,
      "status": "APPROVED",
      "approved_by": "<actual qualified reviewer identity>",
      "decision_id": "<actual approval decision ID>",
      "reference": "<actual applicability and allowance evidence reference>"
    }
  ]
}
```

This is a storage/export contract, not a new approval endpoint. The zero in the
example illustrates an explicitly approved zero; it is not a recommended value.
`allowance_basis_sha256(connection, route)` computes the canonical content hash
of `{"connection": connection, "route": route}` using exact saved dictionaries.
Including the entire route and specification binds a decision to its source
without a circular PDM hash. Changes invalidate the record. Each decision records
one total additive allowance in millimetres on the routed-polyline basis.
Unknown bases, negative/boolean values, missing reviewer/reference/decision,
nonapproved status and stale digests are retained as invalid evidence and never
used numerically. Duplicate or foreign connection records fail export.

A valid record permits only the explicitly named estimate
`provisional_cut_length_mm = routed_length_mm + approved_cut_allowance_mm`.
The exporter cannot authenticate supplied approval metadata. There is no workflow
here to insert decisions, alter historical revisions or claim a reviewer signature.
Any future producer must record real decisions through authorized publication of
a new immutable revision; ordinary exports cannot do so.

## Applicability limits

Every row and the aggregate retain `manufacturing_ready: false`; lengths are
`PROVISIONAL_GEOMETRY`. Missing sizing and manufacturer data, allowance decisions,
virtual anchors, recorded failed/unresolved wire checks and physical violations
remain traceable. Even populated specifications and PASS geometry do not establish
reviewed sizing, termination compatibility or manufacturing release. These are
prototype DB schedules, without manufacturing or standards certification.
Independent qualified electrical review of numeric fixtures and applicability
remains outstanding; synthetic test approval records supply no human approval.
