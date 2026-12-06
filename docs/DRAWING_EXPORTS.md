# Frozen DB drawing exports

`backend/app/documents/drawings.py` implements `panelflow-drawings-1`. It renders
detached publication inputs on the server before the short revision write
transaction. It does not read a DOM, browser workspace, live catalog, or current
project settings. It does not run the optimizer, schematic engine, duct router,
CAD engine or native kernel. The PDF/SVG are prototype DB documentation.

Each new publication with an explicit revision ID stores:

| Artifact type | File | Contents |
| --- | --- | --- |
| `SCHEMATIC_DRAWING` | `schematic.svg` | Saved single-page symbol placement, terminal labels, conductor waypoints and junctions |
| `PANEL_DRAWING` | `panel.svg` | Front, right and top PDM envelope projections |
| `PANEL_DRAWING_KEY` | `panel-key.svg` | Numbered callout key with stable object IDs and rotated envelope dimensions |
| `DRAWING_SET` | `drawings.pdf` | The same three sheets in a self-contained PDF |

All files are content addressed, hash verified and included in the immutable
publication output manifest with renderer version metadata. They travel through
the existing package export/import, duplication and restoration paths. Historical
bytes retain their **source revision UUID** when carried into a new identity;
the owning revision is identified by the download response and manifest. This
preserves the source document, rather than silently changing its title block.

Downloads use:

```text
GET /api/projects/{project_id}/revisions/{revision_id}/drawings/schematic.svg
GET /api/projects/{project_id}/revisions/{revision_id}/drawings/panel.svg
GET /api/projects/{project_id}/revisions/{revision_id}/drawings/panel-key.svg
GET /api/projects/{project_id}/revisions/{revision_id}/drawings/drawings.pdf
```

These routes resolve the original manifest bytes through `RevisionReader` and
the managed asset store. No installed-renderer fallback exists. Replacing the
renderer or editing current requirements/catalogs cannot alter an old download.
Revisions predating drawing publication return `REVISION_OUTPUT_MISSING`; an
explicit new publication/conversion is required. Corrupt or missing original
assets fail integrity verification. Managed artifact URLs also serve PDF/SVG
with their proper MIME types. Local host/origin/session protections are retained.

## Geometry, scale and validation meaning

The schematic adapter explicitly accepts the frozen `SchematicEngine` dictionary
and typed `SchematicPresentation` schema `1.0.0`. The current persisted contract
has one page; it does not infer extra pages or regenerate omitted presentation.
Typed labels use saved `pin.label`, falling back to the exact `terminal_id`.
Legacy labels use the saved terminal `id`. Case and punctuation are preserved.
Crowded top/bottom pin labels rotate perpendicular to the symbol edge to retain
the complete label without overlapping adjacent pin lettering; pin coordinates
and wire waypoints stay unchanged. Long symbol labels wrap within their boxes.
Wire endpoints must equal saved pin coordinates. Shared pin connections and
saved junction markers have connectivity authority; crossing gaps do not create
electrical connections. Coincident tracks retain their saved geometry.

Panel projections use saved enclosure millimetres. Components rotate about the
XY centre using the shared PDM orthogonal transform (`-90`, `0`, `90`, `180`
degrees about Z). Mounting-plate offsets are used once for the plate; component
positions are already in enclosure coordinates. Required plate dimensions must
be present; the renderer does not infer `enclosure minus 60 mm`. The plate's
3 mm thickness follows the existing panel geometry/persistence contract.

Object envelopes include components, plate, rails, ducts, busbars and internal
accessories. Door, gasket, handle and door-parented accessories are omitted from
the explicitly labelled open/internal arrangement. Wires belong to the saved
schematic sheet; this drawing is not a detailed projection of native wire solids,
vendor surface geometry, holes or cutouts. A dimensioned envelope drawing does
not establish exact native CAD availability or manufacturing completeness.

Geometry sheets are A3 landscape (`420 x 297 mm`). A bounded preferred scale is
selected from `1:1`, `1:2`, `1:5`, `1:10`, `1:20`, `1:50`, `1:100`, `1:200`,
`1:500`; panel views share one scale. Print at **100%** to preserve that scale.
Overall enclosure width, height and depth are dimensioned in source mm; plate
dimensions and origin are stated numerically. SVG object rectangles include
`data-object-id` and source geometry metadata for independent inspection.
Labels use paper-space lettering and never change engineering dimensions.
Numbered front-view callouts map to complete stable IDs on a separate A3 key
sheet, avoiding long IDs overlapping adjacent narrow components. That key lists
each rotated axis-aligned envelope's X/Y/Z extents, not machining dimensions.
Its printed `1:1` denotes paper-space lettering; it contains no scaled geometry.

Each sheet prints the revision UUID, units, scale and a physical-validation
summary derived from saved violations. `NO RECORDED PHYSICAL VIOLATIONS` means
only that the saved lists are empty. The same title block explicitly states
`Engineering approval: NOT ESTABLISHED`. Unresolved conductor/manufacturer data
are not promoted to approval; these are prototype assumptions with no standards
or manufacturing certification.

Geometry coordinates serialize to six decimal places in paper mm. Numerical
tests reverse the known sheet transform and compare against the reference
coupon's independent bounds. The existing human-approved native reference
bounds tolerance is **0.05 mm** (see
[native reference qualification](verification/native-reference-qualification.md)).
This renderer does not grant a new human drawing/print tolerance approval.

## Renderer and bundled asset provenance

The implementation uses Python's standard library for SVG XML and PDF 1.4
serialization. Both formats consume the same detached scene, use fixed vector
operators, and omit dates, random identifiers and environment-dependent metadata.
SVG has local glyph references only, escaped literal labels and no scripts,
external links, images, CSS or system-font dependencies. PDF embeds a Type 3
font with a Unicode map for extraction. It has no JavaScript, forms or external
font references. Poppler provides an independent PDF verification path in tests;
it is a test tool, not a runtime or packaged dependency.

`backend/app/documents/drawing_font.py` contains **PanelFlow Grid 1**, an original
5x7 vector-cell lettering table authored with this implementation. No third-party
font or artwork has been copied, downloaded or bundled. Its source ships as an
ordinary Python module, including in the sidecar; no new binary asset packaging
or third-party font license is needed. Source/provenance inspection is available
for human review with this task. This statement does not fabricate a separate
legal or human distribution approval. Existing repository distribution terms
continue to apply to the newly authored source.

The bundled repertoire includes printable ASCII and `Ω ° µ × ± ≤ ≥ – —`.
Unsupported characters raise `DRAWING_GLYPH_UNAVAILABLE`; they are not replaced
by tofu, stripped, transliterated or silently renamed. Adding a font/repertoire
requires a reviewed source/terms record and renderer version change. The compact
grid lettering is a prototype technical style, not an ISO lettering claim.

## Failure boundaries and verification

Absent page geometry, missing plate dimensions, invalid/non-finite coordinates,
unsupported symbol/device rotations, duplicate objects, out-of-enclosure physical
envelopes and mismatched pin endpoints fail with structured `PersistenceError`.
Limits cover 16 MiB input, 20,000 nested entities, 512 characters per label,
88 panel key entries, 2,000,000 crossing comparisons and 32 MiB aggregate drawing bytes. Label/sheet
overflow fails rather than clipping the exported identity. A drawing preparation
failure occurs before the revision write; it cannot replace the previous revision.
New drawings are generated only during explicit publication/conversion, never
Save, autosave or recovery.

`backend/tests/test_drawings.py` covers independent coupon bounds/offsets,
dimensions, literal pin labels, both schematic formats, validation wording,
determinism, unsupported/missing data, frozen managed bytes after renderer
replacement, independent PDF reopening, isolated PostgreSQL revision scoping and
portable history. Its opt-in native check executes the pinned adapter, reopens
STEP in a fresh native process and compares valid named occurrences to drawing
envelopes using the previously approved 0.05 mm reference tolerance.

The attempt report records actual runs, skips and retained reference artifacts.
Human acceptance, other PDF readers/printers, installers, other platforms and
native vendor geometry remain separate verification responsibilities.
