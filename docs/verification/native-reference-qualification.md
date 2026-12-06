# Native reference qualification

P5-T00, 2026-11-29. This records the synthetic reference and the subsequent
complete-board qualification on the supplied local runtime. Task acceptance
remains human-owned. The attempt-01 sections below retain their historical scope;
the attempt-02 result supersedes the successful full-board export limitation.

## Attempt 02 — complete historical DB export

After the unchanged-generator study found six generated boards with unsupported
bends, the user explicitly replied **“Authorize the bounded repair”** to the
proposal in [attempt 02](../../planning/task_reports/P5-T00/attempt-02.md).
New legacy routes use bounded bend-aware terminal/lane transitions and must
retain at least wire radius + 0.03 mm centreline radius. Declared manufacturer
minimums, obstacles, terminal anchors, duct envelopes and physical validation
remain enforced. Missing manufacturer evidence remains UNRESOLVED. Saved routes
are never repaired during export; the frozen attempt-01 bad routes still fail.

The [retained A/B result](../../planning/task_reports/P5-T00/evidence-attempt-02/native-final/run-05/result.json)
saves A with 13 components/20 routes, then B with 15 components/22 routes. It
requests A explicitly while routing, design generation and assembly reconstruction
are forbidden in both parent and export worker. A's original assembly/model pins
produce 896 valid solids and named STEP occurrences; the new B-only components
are absent. B stays the current head. Original PY/preview/declaration bytes keep
their SHA-256 hashes, and retry returns the same READY job. A separate induced
attachment failure verifies rollback of all three artifact records.

The [STEP](../../planning/task_reports/P5-T00/evidence-attempt-02/native-final/run-05/export.step)
SHA-256 is `214bf9b601e91f4ce269eec9ff6c1cd5fcc8c6bfa230d1e5749aa956f2c5bbed`;
the [GLB](../../planning/task_reports/P5-T00/evidence-attempt-02/native-final/run-05/preview.glb)
SHA-256 is `0044c848593b52f0a76f98e44c44ec8ff92a8335a5c870c978fa150c99d819c3`.
The [managed verification bytes](../../planning/task_reports/P5-T00/evidence-attempt-02/native-final/run-05/verification.json)
retain per-feature bounds, volumes, validity, identities, pins, fresh process IDs
and timings. Their SHA-256 is
`a589d3413e207bb21193ba827746fe12f1e260e6f080f6d18372f9aa0f06d67d`.
This is the exact managed artifact byte stream. Earlier run-04's formatted
review copy and exact managed bytes remain preserved in its own directory.

New publications use `db-pipeline-5`, routes/physical-validation stage version 2,
`panel-features-2`, `native-panel-step-2`, `native-tessellation-2` and script
`db-pipeline-5-pivot-2`. The declaration freezes analytic wire lines/arcs at save
time. Native export consumes those parameters using the pinned kernel, verifies
nominal tube volumes, namespaces STEP instance labels, and uses exact surface
bounds independently of preview triangulation. Absolute 0.1 mm preview meshing
fits the existing output limit. Old v1 declarations retain their original builder
branch; existing artifacts and v4 baseline evidence are unchanged.

The fresh STEP-only reader uses `Part.read` plus `Import.insert` in a separate
FreeCAD process. It checks mm units, counts, per-solid and named occurrence bounds,
volumes, validity and semantic parents with the previously approved tolerances.
This is an independent reader path on the same OCCT version, not another vendor
kernel. The current script's [coupon rerun](../../planning/task_reports/P5-T00/evidence-attempt-02/reference-final/result.json)
and [rotation reruns](../../planning/task_reports/P5-T00/evidence-attempt-02/rotations-final/)
also pass unchanged expectations. No new tolerance approval is fabricated.

These A/B revisions are disposable persisted prototype test histories generated
through the existing revision writer. They do not bypass the runtime's unresolved
engineering Publish obligations or claim manufacturer/standards approval. See
attempt 02 for the actual final regression commands and human review status.

## Pivot correction and retained evidence

For a box with local corner coordinates `u`, half-dimensions `h`, world centre
`c` and quaternion rotation `R`, the required transform is `c + R(u - h)`.
For a cylinder, `h = (0, 0, height/2)` and the unrotated axis is +Z.
FreeCAD's `translate(-h)` changes the shape placement; assigning only its
rotation retained `-h` instead of `-R*h`. Left-composing the rotation with that
placement, then translating to `c`, implements the required mapping.
Identity rotations retain their byte-identical script serialization.

The unchanged P0 coupon has centre `(90,120,30)`, box dimensions `(20,40,30)`
and a 90-degree Z rotation. Its bounds remain `[70,110,15,110,130,45]` mm.
The old −30 mm X / −10 mm Y result and every prior attempt remain historical
evidence; neither their expected values nor the frozen reference were edited.

The [new export/reopen evidence](../../planning/task_reports/P5-T00/evidence-attempt-01/reference-01/review.json)
passes every numerical review check: 42 valid solids, mm STEP units, assembly
bounds `[0,0,0,300,400,150]`, exact mounted-part/backplate/wire bounds, zero
per-solid roundtrip bound error, and maximum relative volume error
`2.8991215673884117e-9`. STEP is 281,399 bytes, SHA-256
`8597808a25e7e29106b692fe88716a893cf48f87048e2f74ed1eaa3d70f5b21e`.
Raw export and fresh-process `Part.read` reports retain per-part bounds,
validity, volumes, native/library provenance, PIDs, timing and stdout/stderr.
Export/reopen operations took 327.61 / 225.78 ms, peak RSS 114,564 / 100,892 KiB.
These are single diagnostic observations, not performance qualification.

The six [rotation regressions](../../planning/task_reports/P5-T00/evidence-attempt-01/rotations-02/)
cover BOX and CYLINDER at zero rotation and 90 degrees about X and Z, each
with a fresh STEP reader and independent bounds/analytic volume expectations.
The first regression run had a relative scratch-path harness error; its logs
remain under `rotations/`. The corrected run passed all 12 reference tests.

## Runtime and human authority

Reused FreeCAD 1.0.2 R39319, Python 3.11.13, OCCT 7.8.1 and Qt 5.15.15 through
the existing `AppRun freecadcmd` launcher. The supplied official archive SHA-256
was rechecked before execution:
`e00be00ad9fdb12b05c5002bfd1aa2ea8126f2c1d4e2fb603eb7423b72904f61`.
The review rehashes the archive, launcher, selected loaded libraries and notices.

[P0-T05 attempt 02](../../planning/task_reports/P0-T05/attempt-02.md)
records JacobGM's local execution authorization and explicit “Approve for this
reference test” response: bounds 0.05 mm, sampled length 0.02 mm, roundtrip
volume relative 1e-6 with absolute floor 1e-6 mm³, exact counts and valid solids.
That prior authorization persists for this requested rerun. The frozen JSON's
original proposed-status label is preserved. No new approval is attributed.

P0-T05-NATIVE-001 is resolved for the exporter pivot defect by this passing native
evidence. Lifecycle/state records are untouched. The separate downstream scopes
retain semantic identity (P5-T05/T06), production isolation (P5-T02) and runtime
redistribution/platform qualification (P7). A same-OCCT fresh-process reopen
does not qualify another vendor's reader, manufacturing, or engineering design.

## Generator compatibility

New script metadata uses `db-pipeline-4-pivot-1`; GLB version 3 and engineering
engine `db-pipeline-4` are unchanged. CAD stage input signatures now include the
script generator pin. New PY jobs require that pin and the publication's matching
script version; old queued jobs fail closed. Existing complete revisions are
read by `RevisionReader` from verified original managed files, including their
original script version. Restoring complete revisions reuses those files.
No saved revision, artifact, frozen baseline or historical report was rewritten.

## Bounded native adapter (P5-T01 through P5-T06)

`models/cad_document.py` defines the server-owned `panel-assembly-1` declaration:
finite, bounded millimetre geometry, right-handed enclosure XYZ, unit XYZW
quaternions, centred BOX/CYLINDER and saved enclosure-coordinate TUBE features.
Each feature carries its stable feature/object/PDM IDs, pinned model version,
optional CEM ID, parent and ordered dependencies. Scripts, mesh input, unknown
feature kinds, dangling references and nonfinite geometry are rejected.
`PrimitiveAdapter` retains the existing fast renderer. `panel_features.py` derives
the bounded declaration once from PDM; new publications save its original JSON
in a hash-managed `CAD_ASSEMBLY` artifact with the exact raw PDM digest.

`native_worker.py` uses the existing spawn/resource supervisor, private temporary
directories, structured JSON and the fixed packaged `native_entry.py`. The
server's `PANEL_NATIVE_RUNTIME` points to the supplied runtime directory containing
the archive and `squashfs-root`. Every native call verifies the archive, AppRun and
headless executable hashes; the native process checks actual FreeCAD/OCCT versions.
Requests cannot choose executables or supply Python. Native children receive an
allowlisted environment and private home/profile/cache/tmp locations. The tested
worker bounds are 120 seconds wall / 90 seconds CPU / 2 GiB address space / 32 MiB
output, 64 descriptors and no core dumps; STEP import uses 60/45 seconds.
Cancellation kills the inherited process group. Missing runtime, pin mismatch,
crash, timeout and malformed/missing output produce structured errors; diagnostics
log static stages, exception types and feature digests, with paths redacted.
This remains a resource boundary, not a sandbox against the same OS account.

The native document groups features under stable object labels and the PDM root.
Boxes, cylinders and supported saved wire sweeps remain separate solids. Feature
IDs and semantic mapping are independent of OCCT face numbering. Every box and
cylinder's native bounds are checked against an independent analytic quaternion
transform. Unsupported sweeps fail; no source route is refitted or rerouted.

`POST /api/catalog/cad-models/{model_id}/step` accepts raw STEP bytes and explicit
`origin_x`, `origin_y`, `origin_z`, `alignment_confirmed=true` query parameters.
The global local-session/origin boundary applies. Import is limited to 16 MiB,
100,000 STEP entities and 1,000 solids. Files require explicit mm units; other
length-unit representations, ambiguous units and external references are rejected.
All origins require confirmation. A fresh native process verifies solids, bounds,
volume and tessellation, then a short transaction creates a new DRAFT model version.
Source, metadata and tessellation bytes use the verified managed asset store.
Imports do not activate catalog associations or change CEM/PDM; publishing/selecting
vendor models is a separate explicit catalog action. Imported DRAFT geometry is
not automatically substituted for a saved revision's primitive model.

Native GLB stores feature/object/PDM/model IDs and wire connection/net/route IDs.
Vertices convert mm to metres using 0.001, without axis swapping. Geometry quality
and engineering validation are separate metadata. `TessellationCache` keys exact
declarations, transforms, model versions, tolerances and kernel/generator versions;
its bounded process-local index rechecks managed file hashes on hits. Durable
export intent also keys the complete saved declaration and deduplicates retries.
Frontend picking reads persistent extras and maps PDM component IDs to the existing
CEM selection identity without mutating cached scene nodes.

`POST /api/projects/{project_id}/cad-generation` accepts `file_format: "STEP"`,
`expected_version` and optional `revision_id`. New publications have saved native
input; older publications without it fail closed and retain their original exports.
No on-demand declaration is rebuilt from an old PDM. Restorations reuse declaration
bytes; portable imports can rebind ownership using hash-verified historical source
only when all non-ownership PDM values match. No shape parameters are regenerated.

`step_export.py` exports the saved declaration, then launches another process that
receives STEP only. `Part.read` checks solids; `Import.insert` independently rebuilds
the named hierarchy. Exact counts, valid shapes, mm units, per-part bounds and
volumes, stable feature labels and parent object labels must pass. Only then can
the fenced durable job attach STEP, native GLB and JSON verification records in
one transaction. Historical exports have an explicit immutable revision fence;
live document sequence, project version and lease fencing still apply.
The Export menu offers saved-revision STEP; the PY download stays labelled
“FreeCAD script”. Native runtime distribution and native desktop packaging remain
unqualified; only the fixed worker source is included in the sidecar specification.

## Attempt 01 — saved-board limitation and scope decision

The initial four-feeder 250 A saved-board native attempt failed on
`CAD-ROUTE-NET-MAIN-L1-C01`: its saved centreline includes 1.8 mm bends for a
3 mm wire radius. A native valid sweep cannot be formed from that input. The
100 A catalog configuration also fails the bounded sweep-domain check. These
observations do not change the passing P0 coupon or approve full-board native CAD.

The user explicitly selected **“Keep scope; reject unsupported routes”** during
this attempt. Upstream wire generation/validation and saved routes are unchanged.
`NATIVE_SWEEP_UNSUPPORTED` rejects sampled curvature at or below the wire radius,
before native publication. Regression checks retain the old declaration/PY/GLB
bytes and verify FAILED status, no STEP URL, no native preview/verification
attachment and idempotent failed-job reuse for both catalog configurations.

The qualified coupon demonstrates supported geometry export/reopen and semantic
mapping. Successful full-board STEP attachment from an old complete revision is
**UNVERIFIED**. A controlled publication-boundary test is not geometry evidence.
This distinction is retained in the combined task report; no required acceptance
criterion is waived by the bounded-scope decision.

## Attempt 01 — retained adapter evidence

The [qualified-02 verification](../../planning/task_reports/P5-T00/evidence-attempt-01/qualified-02/verification.json)
records 42 valid solids and 42 named occurrences, distinct export/read PIDs,
all bounds/volume checks and the exact saved declaration/model pins. Its
[STEP](../../planning/task_reports/P5-T00/evidence-attempt-01/qualified-02/panel.step)
is 355,797 bytes, SHA-256
`ec5ff6cbdef4212836b296b1ccfb10c73d36e90f8a91dd8c0051f815e54c9fd6`;
the native [GLB](../../planning/task_reports/P5-T00/evidence-attempt-01/qualified-02/panel.glb)
is 458,412 bytes. Export/read operation times were 304.28/490.32 ms,
process times 465.26/615.31 ms, RSS 112,232/102,292 KiB. These are diagnostic
single samples. Both saved-board rejection inputs/statuses are retained beside it.

Final focused PostgreSQL/native/revision/publication/security checks passed
132 tests without skips; focused backend stage/reference checks passed 48 with
18 opt-in skips. Frontend passed 164 tests and TypeScript/Vite build. Full backend
suite, browser interaction, vendor models/readers and native installers were not
run. See the [attempt report](../../planning/task_reports/P5-T00/attempt-01.md)
for failures corrected during development, commands, evidence and the remaining
unverified successful full-board export criterion.
