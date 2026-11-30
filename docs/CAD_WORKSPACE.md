# Engineering workspace

The project workspace now has a menu bar, shared command toolbar, project browser,
central document tabs, properties inspector, resizable engineering console, and
save/revision status bar. Existing project dashboard and lifecycle APIs are unchanged.

The default browser/inspector widths are 180/224 pixels, leaving about 70–80% of a
normal desktop width to the design area. Drag the dividers or focus them and use
arrow keys. Panels collapse through View or the toolbar. Sizes and visibility are
browser preferences, separate from engineering documents. Below 1100 pixels the
inspector uses an overlay; below 720 pixels both side docks use overlays. Narrowing
the window closes them automatically; they can be reopened through the toolbar.

The existing React Three Fiber, SVG layout, React Flow schematic, BOM and questionnaire
components are integrated, with embedded modes removing duplicated docks. The shared
selection is an opaque engineering ID in `selectionStore`, with a compatibility
facade for existing project-store consumers. PDM component and schematic symbol IDs
normalize to CEM component IDs; physical routes and schematic wires normalize to
conductor IDs, and schematic pins normalize to terminal IDs. No CEM/PDM instances,
connectivity, sizing or catalog specifications are recreated by the shell.

`commandStore` retains an explicit operation or history proposal and its idempotency
key. Preview, commit and undo/redo history requests use the central HTTP client.
Cancellation, changed local inputs and changed document/project context fence late
responses. Rejection retains the proposal and shows the server code and message in
the console. Successful commits advance only the returned working document; saved
published revisions stay immutable. Physical gestures keep a transient preview and
commit one `MoveComponent` on release. Coordinate fields in 2D, 3D and the inspector
use the same enclosure-mm command path and snap preferences. Both viewers install
only the returned PDM. Undo/redo uses server operation history, including after reopen.
Freeform rotation controls remain disabled. The inspector offers only rotations
permitted by reviewed catalog and mounting data, using an explicit previewed
`RotateComponent` operation. Camera, visibility, explode and grid preferences
emit no engineering operations.

The typed schematic page is a presentation projection with stable symbol/pin IDs.
Symbol release commits `MoveSymbol`; labels and valid shared-pin junction markers
use presentation operations. They do not edit CEM connectivity. Pin gestures open
`ConnectionPreview`, requiring an existing net and explicit conductor dimensions.
Create/replace/delete must preview electrical effects, invalidated routes and removed
nets before Apply. The server checks explicit terminal/supply evidence; labels and
crossings never establish connectivity. Missing evidence remains a rejection.

The catalog supports `AddComponent` with an exact published component version,
explicit zone/rail/enclosure coordinates and unconnected catalog terminals. Apply
requires a successful server preview. The inspector's removal tool previews the
server dependency closure and requires explicit confirmation before `RemoveComponent`.
Catalog specifications and mechanical hardware remain read-only. Measure reports
the center-to-center distance and axis deltas of two
selected physical components, using the current transform draft in millimetres.

The supported operation surface is bounded:

| User action | Shared operation / authority | Current boundary |
| --- | --- | --- |
| 2D drag, 3D gizmo or coordinate/inspector edit | `MoveComponent`, working PDM | One release/field commit per undo group; placement policy checked, routes retained dirty. |
| Symbol drag, label or shared-pin junction marker | `MoveSymbol`, `UpdateSchematicLabel`, `UpdateJunctionPresentation`, schematic page | Presentation only; CEM hashes/connectivity remain unchanged. |
| Pin connection or selected wire replace/delete | `ModifyElectricalConnection`, CEM plus dependent PDM/page changes | Explicit conductor data, preview and Apply required; absent supply/terminal evidence rejects. |
| Catalog insert / inspector remove | `AddComponent` / `RemoveComponent` | Exact catalog version and explicit placement; removal requires confirmation of the exact dependency closure. |
| Undo / redo | Version-fenced server history | Persists across reopen; changed inputs can fence older history. |
| Recompute saved document | Durable job, then reviewed `ApplyGeneration` | Poll stage progress in Activity & errors; explicit Apply updates the working document as one undo group. |
| Requirement/rating/enclosure and page regeneration commands | `UpdateRequirement`, `ChangeComponentRating`, `ResizeEnclosure`, `RegenerateSchematic` in backend registry | Command APIs exist; questionnaire/enclosure forms still save input drafts through the document PUT. These forms are not shared-operation undo tools. |
| Rotate, rail/duct geometry editing, general CAD editing | Unavailable | Nonzero rotation is rejected; mechanical/catalog definitions remain read-only. |

Successful draft operations can leave `requirement_rules`, `physical_constraints`,
`routing` and `physical_validation` checks `UNRESOLVED`. Movement checks saved
backplate/enclosure bounds, depth, collisions, clearances and prototype thermal
density, but does not reroute, refresh thermal metadata or establish mounting,
oriented-solid, bend/earth or complete electrical validity. Existing route geometry
may describe the previous placement. `UNRESOLVED` is not PASS. Automatic generation
still requires zero physical violations, including warnings. These are prototype
DB assumptions, not manufacturing or standards certification.

`OperationPreview` shows retained errors/proposals and dirty stages. Save preserves
the working document without rerouting or publishing; transient physical previews
and legacy schematic overlays cannot override its saved geometry on reopen. Explicit
recovery still retains unfinished edits. Recompute executes the saved document's
dirty dependency closure and retains a review proposal. Manual intent remains
protected; execution and proposal acceptance do not publish a revision.
The current labels and actual effects are:

| Label | Actual behavior |
| --- | --- |
| `Save project`, `Save draft`, `Save & close` | Save input drafts/metadata; accepted engineering operations are already durable. No generation, rerouting or publication. Transient mesh previews are not saved as authoritative PDM. |
| `Recompute saved document` | Submit asynchronously and poll stage progress. Save input drafts and resolve recovery/transient edits first. |
| `Cancel job` / `Retry recompute from saved base` | Persist cancellation; retry creates a new job against the current saved document. Transport errors retain submission keys for exact acknowledgement recovery. |
| `Apply recompute proposal` | Review changed model/target/field records, then explicitly accept against the unchanged base. Completion alone cannot change editor state. |
| `Generate & publish revision (legacy)` | Combined generation/publication for untouched input-only documents only. This is an explicitly labeled compatibility action. |
| `Publish unavailable` | Disabled after changed-input Save, CEM or generation intent. Recompute is available; publication of edited documents remains unavailable. The store and server enforce the same boundary. |
| `Automatic change unavailable` | Questionnaire single-field generation is disabled for working documents; input drafts remain editable and recoverable. |

The server returns `GENERATION_PROPOSAL_REQUIRED` after a document edit or when
CEM/generation intent exists. All Publish entry points use the same eligibility
check, including the toolbar/Design menu, project history, questionnaire and legacy
Header. Disabled actions explain their limitation. Activity & errors now provides
Recompute progress, failure codes, stage records and proposal review/acceptance.
The toolbar also exposes Recompute. Polling resumes after page reload using the
retained job ID and submission key; recent server jobs can also be discovered.
Polling stops at a terminal result and resumes for a new submission. Transient
transport errors retain the same intent; an acknowledged job with unknown status
must be refreshed before another submission. Recompute has a bounded parent
lifetime (120 seconds by default); overdue work fails with `RECOMPUTE_TIMEOUT`
and cannot attach a late result. Cancellation and failures preserve the document.
Applying a result checks document ID, sequence, project lock, content hash and local
draft state before and after the request. Newer edits remain in the editor with a
visible conflict. Display preferences are separate. Successful recompute acceptance
can clear working dirty stages; published output remains stale and immutable.
End-to-end publication of edited documents is still unavailable. Earlier phase 2
boundaries are recorded in [phase 2 verification](verification/phase-2-acceptance.md).

The mutation audit distinguishes model edits from input/lifecycle/display state:

| Path | Durable write, authority and fences | History and recovery |
| --- | --- | --- |
| Physical gesture or coordinate field | `MoveComponent` batch installs returned working PDM; document ID/sequence, project lock, revision base and PDM hash are checked. | Transient pointer/field preview, one release/blur group; server undo/redo survives reopen. Recovery can retain unfinished preview; Save never promotes it to PDM. |
| Symbol move, wire label, shared-pin junction | Presentation operations install returned schematic; same base fences plus schematic hash. | Local drag only until commit; one group. CEM connectivity stays unchanged; saved page reopens without regeneration. |
| Electrical create/replace/delete | `ModifyElectricalConnection` preview then Apply; CEM plus dependent PDM/page hashes and base fences. | Explicit effect review; rejection retains proposal and idempotency key. History restores exact snapshots. |
| Catalog insertion/removal | `AddComponent` exact version and server preview; `RemoveComponent` dependency-closure confirmation; affected-model hashes and base fences. | One accepted batch/group, server result only. Cancellation/rejection makes no durable model change. |
| Requirement/enclosure local input and submission | Local setters retain drafts; explicit Save sends input-only document PUT with L/S, then metadata PATCH with advanced L. CEM/PDM remain untouched and dirty. | Separate lifecycle Save contract, no operation group. Unfinished input uses browser/server recovery with independent R and explicit Recover/Discard; conflicts retain edits. |
| Recompute / automatic generation | Durable recompute job or read-only generation API preview; exact retained candidate acceptance through dedicated endpoint with digest, base fences and idempotency key. | Recompute has workspace review UI. One shared undo group; manual intent protected. No revision/artifact publication. Legacy combined action remains restricted. |
| Undo/redo, Save/reopen | Server history uses L/S, revision base and content hash. Save cannot replace engineering snapshots; reopen reads them. | Applied operation groups are durable; version drift conflicts visibly. Save is not an additional geometry history group. |
| Camera, visibility, selection, grid and dock sizes | Workspace/display state only. | No engineering operation required; separate browser preference persistence. |

No supported engineering tool bypass was found in the reviewed physical,
schematic, electrical or catalog bindings. Input Save intentionally has its own
current contract. D01 describes structurally valid Save through operations, whereas
the versioned P1 input API and current forms preserve direct input Save. The literal
P2 all-mutations criterion therefore needs a human scope decision; this audit does
not exempt input submissions by inference or claim full phase acceptance.

Camera controls include fit, zoom, isometric/front/top/right 3D views, and the existing
native/full-window fullscreen fallback. Three.js uses live canvas dimensions and
updates the orbit target during fitting. React Flow observes its container and refits
after panel resizing. The 2D SVG uses a responsive viewBox and zoom controls. Panel
resizing does not remount the canvas. Camera requests are consumed once rather than
replayed when changing document views.

Keyboard shortcuts: Ctrl/Command+S saves, Ctrl/Command+Z undoes the latest operation,
Ctrl/Command+Shift+Z redoes it, V selects, M moves, F fits, Shift+F maximizes.
Text fields retain native undo. Menus support arrows and Escape; dialogs trap focus.

The console shows backend validation, errors, current engineering values, and actual
generation/export state. Generation is indeterminate because the existing synchronous
API does not publish stage progress. No synthetic percentages or engineering results
are displayed. Exports continue to use the saved revision and existing API endpoints.

The Documentation view now exposes **CAD jobs & documentation**. Export menu,
BOM script and 3D download/job shortcuts open this same panel. Choose a saved
revision to view its bounded PDM hierarchy, managed artifacts, CAD job states and
frozen documentation. History selection uses the existing read-only revision
workflow and requires local edits/recovery to be resolved. Browser hierarchy
selection uses PDM IDs and the shared CEM/conductor normalization, so the inspector,
SVG, React Flow and Three.js select the same engineering object. The tree groups
devices under their saved rails and lists mechanical hardware and wire routes;
it is not an arbitrary CAD feature editor. Objects absent from the displayed PDM
cannot be selected. The tree is limited to 10,000 objects.

Artifact rows identify owning revision, format, generator, status, hash, byte size
and scope. READY downloads require a managed `/api/artifacts/{id}/content` URL
for that revision, hash and size metadata, and matching received bytes. The server
also verifies managed files. GLB remains a tessellated preview; STEP represents
bounded exact geometry; a saved Python script requires separate native execution
verification. Frozen PDF/SVG drawings retain their original source revision printed
on the sheet even after restore/import; rows identify the owning revision.
Original saved downloads remain available across generator-version drift. Missing
outputs are shown explicitly and are never reconstructed by opening the panel.

New STEP jobs require a complete frozen bundle, a verified `panel-assembly-1`
declaration and zero saved physical violations. Preview jobs additionally require
the current compatible revision. The backend has no general kernel capability
endpoint: request buttons describe prerequisites, and the worker checks the pinned
native runtime. Pending artifact states are rediscovered on reopen and polled while
the panel is mounted. Worker and compatibility error codes remain visible; switching
project/revision aborts reads and fences late downloads/job acknowledgements.
No job result replaces working geometry or publishes a revision.

BOM CSV, parts JSON, terminal/wiring JSON and provisional wire-cut CSV use explicit
revision endpoints backed by verified frozen snapshots. Their names include revision
number and UUID. These documents establish neither engineering approval nor
manufacturing/standards certification. Provisional lengths, missing manufacturer
data and allowance blockers remain in the schedules. STEP import is unavailable
here: the existing backend import contract requires a catalog model identity and
human-confirmed origin, creates a new draft catalog version and cannot replace
project geometry. The workspace has no eligible catalog import capability context.

Frontend tests cover shell navigation, selection normalization, inspector synchronization,
measurements, dividers, responsive collapse, save shortcuts, generation state, camera
zoom/aspect/orientation, non-replayed fullscreen, and schematic ResizeObserver cleanup.
The existing viewer, project lifecycle, and API tests remain in place.

## CAD interoperability and platform limits

The initial approved pilot target is the measured Arch Linux **x86_64** host.
Windows, macOS, ARM and other Linux distributions have no interoperability or
installer support claim. Tauri's `bundle.targets: "all"` is build configuration;
it does not establish tested platform support. Clean installation, installed
upgrade and installed Tauri hardware WebGL remain unverified, including on Linux. Automated
Linux checks exercise a newly frozen sidecar, actual native export/reopen,
saved-data restart and active-worker shutdown; these do not qualify an installed
Tauri application. See the [phase 5 acceptance evidence](verification/phase-5-cad-acceptance.md)
for actual commands, results and outstanding checks.
The separate Chromium hardware check records the actual Intel renderer and
exercises picking, drag and camera gestures; it does not qualify Tauri WebKit.

The bounded native output is **STEP AP214**, with a native tessellated GLB and
JSON verification record attached only after a separate STEP-only process
reopens the export successfully. This reader uses the same pinned OCCT kernel;
other CAD vendors/readers have not been qualified. PDM, exact declarations,
STEP and drawings use millimetres; GLB vertices use metres (`0.001` conversion),
with enclosure XYZ preserved. The existing viewer uses 100 mm world units.
PDF/SVG panel sheets show saved envelopes and schematic presentation; they do
not reproduce all native device surfaces, wire solids, holes or cutouts.
Print the A3 sheets at 100% for their stated scale.

Native work requires the separately supplied, hash-pinned Linux FreeCAD 1.0.2 /
OCCT 7.8.1 runtime selected through the backend's `PANEL_NATIVE_RUNTIME`.
The Tauri bundle declares only `panel-backend`; the PyInstaller specification
includes the fixed native entry script but does not bundle FreeCAD. PostgreSQL,
database readiness, the managed asset store and compatible saved model/generator
pins are also required. Runtime redistribution and installer qualification remain
separate human decisions. A saved `.py` download is script text; no FCStd, IGES,
DXF or general parametric CAD interchange capability is advertised here.

Build-only sidecar dependencies are pinned in `backend/requirements-desktop.txt`.
The configured queue consumer retries an unavailable database; `/ready` reports
503 until migration/database readiness is restored. PostgreSQL remains separately
provisioned, not an automatically installed or launched Tauri service. Closing
the wrapper's sidecar pipe requests graceful backend shutdown and worker cleanup.
The [Linux manual procedure](verification/phase-5-linux-desktop-procedure.md)
covers installed launch, upgrade, outage recovery and physical GPU checks.

Missing or corrupt assets, unavailable runtime/pins, unsupported saved sweeps,
native crashes and reopen mismatches fail explicitly. Opening a historical
revision or downloading its original files never repairs routes, rebuilds a
missing declaration or regenerates drawings. Original bytes remain authoritative;
ownership can change during package import/restore while the printed source
revision stays frozen. Numerical CAD verification does not grant engineering,
manufacturing or standards approval.
