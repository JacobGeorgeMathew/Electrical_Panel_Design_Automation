# Phase 5 CAD and document interoperability evidence

P5-T11, attempt 02, 2026-11-30. Human task acceptance remains pending.
Current assessment: **PARTIALLY_COMPLETED** until the required actual-machine
profile is executed. Linux x86_64 is the only candidate target; Windows/macOS
and other untested platforms remain excluded. Software verification cannot grant
installer, hardware GPU, engineering or redistribution approval.

The [attempt-02 report](../../planning/task_reports/P5-T11/attempt-02.md) and
[diagnostic record](../../planning/task_reports/P5-T11/diagnostic-attempt-02.md)
separate reproduced failures, measured causes, changes and final test results.
New evidence is in
[`evidence-attempt-02`](../../planning/task_reports/P5-T11/evidence-attempt-02/).
The original attempt report, failed outputs and frozen baselines are preserved;
the new source attestation does not rewrite the old source manifest.

## Attempt 02 corrections and remaining qualification

| Required profile | Current evidence |
| --- | --- |
| native_cad | PASS: 68 native-related regression cases, including actual pinned import/export/fresh STEP reopen and current/historical audit; AppImage-extracted native worker also passes |
| browser | PASS: complete real Chromium suites, 17 software-WebGL and 17 physical Intel GPU cases, zero skips/retries; original recompute waits unchanged |
| postgres_isolated | PASS: full confirmation 1,336 passed / 2 optional timing skips / 0 failed, 1,935.70 s; pytest and monitor both exit 0. First green JUnit with monitor 143 is preserved separately |
| manual_platform | NOT RUN: clean installed Linux, genuine installed upgrade, actual Tauri/WebKit window/GPU lifecycle; procedure below |

- The 12-feeder candidate needs the larger enclosure under the existing strict
  duct/bend constraints. The smaller candidate fails an actual obstacle-clear
  terminal transition. Selection is deterministic; no feeder special case or
  relaxed policy was added.
- P5-T08's intentional SVG/drawing publication changes explain the three old
  source-hash differences. A separate immutable source-revision manifest covers
  current workers/transport/engineering sources and hashes the historical parent.
- Changed rule pins already invalidate every dependent signature. Tests now
  distinguish failed enclosure attempts from reusable successful outputs and
  verify unchanged history and independent dependencies.
- Measured routing/validation reuse preserves all output hashes. Recompute now
  has a parent deadline and terminal failure fence; configured consumers recover
  after startup database outages. Polling terminates on terminal results and
  protects uncertain submissions. Same-size schematic replacement refreshes
  ReactFlow handle bounds.
- A newly frozen Linux sidecar executes real native STEP export/reopen, restart
  with saved data and shutdown during an active worker. Tauri closes its pipe
  instead of bypassing cleanup with an immediate kill. This is automated process
  evidence, not an installed Tauri or hardware-rendering result.

Final automated suite results are recorded in the attempt-02 report. Actual
**clean installation, installed upgrade, installed Tauri window lifecycle and
Tauri hardware WebGL remain NOT RUN**. Follow the
[precise Linux operator procedure](phase-5-linux-desktop-procedure.md), retain
package hashes and observations, then request authorized human acceptance.
The orchestrator's original task state and human acceptance records are not
manually changed by this evidence packet.

The host exposes an Intel UHD Graphics TGL GT2 GPU. A real Chromium hardware
renderer probe, focused picking/drag/orbit/wheel test and full 17-case suite
passed, with saved
engineering data unchanged by camera navigation. Opt-in
`PANEL_E2E_HARDWARE_WEBGL=1` rejects SwiftShader/llvmpipe/software fallback and
attaches the renderer/browser version to every test. These are actual hardware
browser results, separate from the unrun installed Tauri WebKit/driver profile.

The new AppImage was built, extracted and retained with its SHA-256 in
[packaging metadata](../../planning/task_reports/P5-T11/evidence-attempt-02/packaging-artifacts.json).
[Payload verification](../../planning/task_reports/P5-T11/evidence-attempt-02/appimage-integrity.json)
accounts for linuxdeploy's ELF RUNPATH change and proves the complete appended
Python archive is unchanged. Actual extracted-sidecar export/reopen, saved
restart and active-worker cleanup pass using fixture-owned PostgreSQL/assets.
Those direct process tests use the development local-session origin; installed
Tauri release credential handoff remains in the manual profile. Build dependencies
are pinned in `backend/requirements-desktop.txt` (PyInstaller 6.22.3 and hooks
2026.10). PostgreSQL and the separately pinned FreeCAD runtime are not bundled.

The new current/historical export and read-only float32 mesh audit passed again:
historical A has 896 valid semantic solids, current B has 908; maximum named STEP
bound error is 1.000001e-7 mm and actual GLB vertex-bound error is 0.021876 mm.
Source IDs, PDM hashes, mm/m conversion, drawing envelopes and original artifact
bytes agree. See the
[new numerical audit](../../planning/task_reports/P5-T11/evidence-attempt-02/full-cross/audit.json)
and [saved cases](../../planning/task_reports/P5-T11/evidence-attempt-02/full-cross/result.json).
The existing tolerances below are unchanged. This remains synthetic prototype
fixture qualification, not general CAD-reader or engineering approval.

The [full confirmation JUnit](../../planning/task_reports/P5-T11/evidence-attempt-02/full-postgres-confirmed.xml),
[raw log](../../planning/task_reports/P5-T11/evidence-attempt-02/full-postgres-confirmed.log),
[command and monitor status](../../planning/task_reports/P5-T11/evidence-attempt-02/full-postgres-confirmed-execution.json)
and [pytest-owned status](../../planning/task_reports/P5-T11/evidence-attempt-02/full-postgres-confirmed-pytest-exit.json)
record the final automated result. Both complete backend runs exercised 68 native-related
cases without skips. The only two skips are optional performance timing cases.
The [teardown audit](../../planning/task_reports/P5-T11/evidence-attempt-02/database-teardown-audit.json)
confirms all owned fixture databases were removed and the two pre-existing names
remain. All 216 inventoried attempt-01/baseline files retain their original hashes.

## Historical attempt 01 evidence

The remaining sections preserve the original 2026-11-29 numerical evidence and
its limitations. Their failure counts and packaging observations describe
**attempt 01**, not the corrected attempt-02 regression run. Refer to the report
linked above for current test results and build evidence.

P5-T11, attempt 01, 2026-11-29. Human task acceptance remained pending.
Assessment: **PARTIALLY_COMPLETED**. Local native evidence passed; the full
PostgreSQL and browser profiles failed, and manual platform verification is unrun.
This packet records prototype software verification, not engineering,
manufacturing, standards or runtime redistribution approval.

## Attempt 01 scope and platform matrix

The [approved product scope](../decisions/approved-product-scope.md) selects the
measured Arch Linux x86_64 host as the initial pilot target. It does not qualify
an installer or a general supported distribution. `bundle.targets: "all"` in
the [Tauri configuration](../../frontend/src-tauri/tauri.conf.json) requests
build targets; it is not a statement of tested platform support.

| Platform / execution context | This attempt | Support boundary |
| --- | --- | --- |
| Arch Linux x86_64, kernel `7.3.5-arch1-1`, source backend | Automated native and database checks; results below | Local prototype evaluation only |
| Same host, Chromium with SwiftShader WebGL | Real browser suite; results below | Software WebGL evidence; hardware drivers and Tauri webview unverified |
| Linux packaged Tauri clean install / upgrade | NOT RUN; no actual-machine installer exercise | Excluded from release support claims |
| Other Linux distributions / architectures | NOT RUN | Excluded |
| Windows x86_64 / ARM | NOT RUN; deferred by approved scope | Excluded |
| macOS Intel / Apple Silicon | NOT RUN; deferred by approved scope | Excluded |
| Mobile / hosted remote browser deployment | NOT RUN; outside approved pilot | Excluded |

No platform gains release qualification from this document. The missing manual
profile remains a required acceptance gap, including on this Linux host.

## Attempt 01 execution evidence

| Required profile | Result | Evidence |
| --- | --- | --- |
| `native_cad` | PASS on the local Linux runtime | Native/reference/drawing groups passed (67 cases), plus the final current/historical acceptance test and numerical audit; retained STEP/GLB/verification below |
| `postgres_isolated` | FAIL | Full run exit 1: 1,315 passed / 3 failed / 2 optional timing skips in 2,844.85 s; 204 database-dependent cases passed, one failed, two timing cases skipped |
| `browser` | FAIL, reproduced unloaded | Initial 15 passed / 2 failed in 5.6 min; final 15 passed / 2 failed in 4.7 min, exit 1; same two recompute Apply timeouts at 90 s; WebGL and historical managed PDF cases passed |
| `manual_platform` | NOT RUN | No clean installation, upgrade, packaged sidecar/worker or hardware-WebGL exercise; not waived |

The [attempt report](../../planning/task_reports/P5-T11/attempt-01.md) records
working directories, interpreter commands, exit codes, failures and omissions.
Retained native inputs/outputs are under
[`evidence-attempt-01`](../../planning/task_reports/P5-T11/evidence-attempt-01/).
These task-report files follow the repository's existing ignored planning path;
they are local review evidence, not automatically tracked release artifacts.

The full suite collected 1,320 existing cases before the new acceptance file was
created; the final new regression ran separately with the same backend interpreter.
The full-run [JUnit](../../planning/task_reports/P5-T11/evidence-attempt-01/panelflow-p5-t11-postgres.xml)
and [raw log](../../planning/task_reports/P5-T11/evidence-attempt-01/panelflow-p5-t11-pytest.log)
are retained. All 67 native/reference/drawing-group cases passed without skips.
The only two skips require the optional `PANEL_MEASURE_BASELINE=1` timing flag;
this task did not enable a performance measurement profile.

## Attempt 01 open findings and acceptance limits

| Finding | Actual evidence | Required follow-up |
| --- | --- | --- |
| 12-feeder enclosure expectation | `test_generation_satisfies_all_physical_constraints[12-ENC_800_1200_300]` received `ENC_1000_1200_300`; failed at the enclosure assertion | Review the legacy expectation against the bend-aware generator; preserve strict constraints |
| Frozen source-pin mismatch | `test_input_and_version_pins` fails; read-only comparison identifies `app/persistence/assets.py`, `app/services/project_package.py`, `app/services/project_service.py` | Review current source provenance/version policy; do not overwrite frozen historical pins to silence the test |
| Rule-pin invalidation execution records | `test_changed_rule_pin_invalidates_cached_full_and_incremental_without_rewriting_history` fails at line 186: some incremental records are not `EXECUTED` | Investigate cache-consumption/invalidation expectations; candidate, snapshot, CAD and BOM equality assertions passed before this failure, but later cache/history assertions were not reached |
| Browser recompute deadline | Both full runs fail `jobs.spec.ts` at lines 21/69 waiting 90 s for Apply; unloaded context shows initial route failure, successful retry and all listed stages executed while job remains RUNNING | Diagnose actual job readiness/latency; contention is not a sufficient explanation; unchanged deadlines and both runs' traces retained |
| Platform qualification | No clean install, upgrade, installed Tauri sidecar/worker or hardware-WebGL check | Actual-machine manual profile and human review required before release support claims |

These runtime files, frozen expectations and physical policies are unchanged by
this task. No failure is suppressed or converted into an engineering approval.
The numerical native evidence covers the synthetic coupon and the two saved
4/5-feeder test histories; it does not qualify every catalog/device/feeder count,
third-party CAD reader, printer or platform.

The guarded convenience launcher refused pre-existing disposable database names
before collecting tests. Read-only investigation found no connections to either
exact name; they were preserved. The authorized direct full pytest profile used
its own fresh fixture database and temporary assets. Afterward the disposable
integration/upgrade-name listing contained only the same two pre-existing names.
The browser uses a separate owned `panel_e2e_<uuid>` database with verified teardown.
The initial and final browser cleanup checks passed for their exact allocated
names. After all runs, the maintenance database count returned to its initial
value of 12; the two pre-existing fixture databases remain untouched.

The [final browser report](../../planning/task_reports/P5-T11/evidence-attempt-01/browser-report-final/index.html)
and [traces/screenshots/page context](../../planning/task_reports/P5-T11/evidence-attempt-01/browser-final/)
retain the unloaded failure. The
[initial report](../../planning/task_reports/P5-T11/evidence-attempt-01/browser-report-initial/index.html)
is preserved separately. No browser retries, timeout increases or source changes
were introduced between these full runs.

Criterion 1 remains **UNVERIFIED** without actual-machine platform qualification.
Criterion 2 is **PASS for the recorded prototype fixture scope**: saved current/
historical identities and units agree, and untested platforms/readers are excluded.
This packet recommends no automatic phase or release acceptance.

## Representation checks and attempt 01 numerical evidence

| Check | Source / oracle | Meaning and limit |
| --- | --- | --- |
| Native probe, panel export, STEP import | `test_native_cad.py` | Actual pinned worker; mm origin confirmation, solid validity, bounded import and a new DRAFT catalog version; no project replacement |
| Reopen | `step_export.compare_reopened`, native regressions | Fresh STEP-only `Part.read` and `Import.insert`, exact counts and named parent occurrences, units, bounds and volumes; same OCCT version |
| Wire sweep | Reference coupon, `test_native_step_completion.py`, frozen v1 rejection cases | Supported positive inner radius succeeds; unsupported old saved routes fail without refitting or native publication |
| Current and historical full board | `test_phase5_cad_acceptance.py` | Two persisted test histories; export both saved declarations with input regeneration forbidden; compare PDM hashes, feature/model IDs, STEP, native GLB, drawing metadata/backplate and unchanged head/original bytes |
| Historical A while B is head | `test_complete_historical_db_native_step` | A has 13 components / 20 routes; B has 15 / 22; exclude B-only owners from A output; three related artifacts attach atomically and retry deduplicates |
| Missing/corrupt assets | Drawing, revision-output and revision-reader tests | Explicit integrity failure; no rerender/rebuild fallback |
| Worker failures | Native failure boundary and `test_job_worker.py` | Injected native crash/timeout/malformed output; actual subprocess exit/timeout/cancellation/resource limits and publication fences. No claim of deliberately crashing OCCT itself |
| Frozen PDF/SVG and schedules | Drawing, BOM and wiring-export tests | Saved source identities/units and original bytes across history/import; PDF reopened with independent Poppler; provisional wire lengths remain provisional |
| Browser | Existing real Playwright suite | WebGL picking/drag, durable undo/reopen, stale edits and managed historical PDF download; no jsdom substitution |

The panel drawings intentionally represent axis-aligned saved envelopes, not a
full projection of each native surface. The common exact backplate and enclosure
dimensions provide cross-representation dimensional checks. The schematic carries
wire/terminal IDs; detailed native wire sweeps belong to STEP/GLB. Original
primitive GLB/PY bytes are preserved alongside native outputs rather than treated
as geometrically identical serialization formats.

The final integrated test passed in **115.00 s**, exit 0. Its
[retained cases and hashes](../../planning/task_reports/P5-T11/evidence-attempt-01/cross-identity/result.json)
and [read-only numerical audit](../../planning/task_reports/P5-T11/evidence-attempt-01/cross-identity/audit.json)
record these actual results:

| Saved board | Components / routes | Valid solids / named occurrences | Maximum named STEP roundtrip bound error | Maximum relative volume error | Maximum actual float32 GLB bound error |
| --- | --- | --- | --- | --- | --- |
| Historical A | 13 / 20 | 896 / 896 | 1.000001e-7 mm | 4.135585e-13 | 0.021876 mm |
| Current B | 15 / 22 | 908 / 908 | 1.000001e-7 mm | 5.220631e-14 | 0.021876 mm |

For both boards the saved cabinet/drawing envelope is `[0,0,0,800,1000,300]` mm;
the complete native assembly bounds are `[0,0,0,800,1000,345]` mm because door
hardware projects beyond the cabinet. The first new test incorrectly equated
these extents and failed by 45 mm. Its oracle was corrected to compare the native
cabinet shell and exact backplate with their corresponding drawing envelopes,
while retaining both total extents. This changes no geometry or tolerance. The
failed log/XML remain preserved; the corrected test passed before further stable
route/model identity assertions were added, then the final source passed again.

[`phase5_cad_evidence_audit.py`](../../backend/tests/phase5_cad_evidence_audit.py)
rehashes the retained managed files, checks saved PDM/drawing provenance and
reads float32 positions from each GLB binary buffer. Thus the mesh error above is
measured from actual serialized vertices, not copied accessor-bound metadata.

## Shared tolerances and identities

No tolerance or frozen input is changed in this task. The prior human-approved
reference limits are recorded in
[native reference qualification](native-reference-qualification.md).

| Quantity | Acceptance check |
| --- | --- |
| Native export/reopen bounds | Absolute 0.05 mm, per axis, assembly and named occurrences |
| Volume roundtrip | `max(1e-6 mm³, original volume × 1e-6)` |
| Solids / semantic occurrence counts | Exact; every expected solid valid |
| Sampled reference wire length | 0.02 mm; applies to the reference test |
| Native preview meshing | 0.1 mm linear deflection by default, saved in the declaration |
| Native GLB mesh bounds versus exact bounds | Test comparison 0.000101 m (0.101 mm); preview bound check, not manufacturing tolerance |
| Drawing coordinates | Six decimal places in paper mm; exact source dimensions retained in metadata; no new print tolerance approval |
| Identity / units | Exact PDM/revision digest, feature/object/model pins and route/conductor/net IDs; STEP/PDM/drawings mm, GLB m via 0.001, no axis swap |

The current generator family is `db-pipeline-5`, `panel-features-2`,
`native-panel-step-2`, `native-tessellation-2`, `panelflow-drawings-1` and script
`db-pipeline-5-pivot-2`. Existing v1 declarations and original managed artifacts
retain their own pins. Older revisions lacking frozen exact input are explicitly
ineligible for a new native job; opening them does not reconstruct that input.
Frozen document title blocks retain the source revision UUID after portable
ownership rebinding. Owning revision metadata remains separately available.

## Attempt 01 packaging inventory

| Layer | Inspected dependency / boundary | Verification limit |
| --- | --- | --- |
| Backend controller | Existing `backend/.venv/bin/python`, Python 3.14.10; pytest 9.1.1, psycopg 3.3.6, FastAPI 0.143.2, SQLAlchemy 2.0.55, Pydantic 2.14.1 | Source environment only; no dependency installation/environment replacement |
| Native worker | FreeCAD 1.0.2, OCCT 7.8.1; separate conda Python 3.11 runtime | Not imported into backend Python; fixed server-owned subprocess entry |
| Runtime archive | `FreeCAD_1.0.2-conda-Linux-x86_64-py311.AppImage`, SHA-256 `e00be00ad9fdb12b05c5002bfd1aa2ea8126f2c1d4e2fb603eb7423b72904f61` | Archive, extracted AppRun and freecadcmd checked by `runtime_launcher`; not redistributed |
| Native loader | Extracted `AppRun freecadcmd`, `QT_QPA_PLATFORM=offscreen`; native reports Python 3.11.13 / Qt 5.15.15; bundled OCCT/PySide plus host ELF/glibc 2.44 | No display/FUSE requirement for this extracted launch; other hosts/loaders untested; license/dependency shipment review remains open |
| Worker budgets | Default 120 s wall / 90 s CPU / 2 GiB address space / 32 MiB output / 64 descriptors / no core dumps; import 60/45 s | Process resource boundary, not an adversarial same-account sandbox |
| Tauri | `frontend/src-tauri`, Tauri 2; Cargo manifest Rust ≥1.90; only `binaries/panel-backend` declared | Build targets `all` do not package/qualify the native runtime; no installer build/start/upgrade run here |
| Linux webview build libraries | Cargo lock includes GTK, WebKit2GTK, JavaScriptCore, Soup3 and Wry; host `pkg-config` reports GTK 3.24.52 / WebKit2GTK 2.54.3 / libsoup 3.8.1 | Library discovery only; no packaged webview rendering or installed dependency-resolution qualification |
| Sidecar | `backend/panel-backend.spec` includes `app/geometry/native_entry.py`; explicit binary list empty | `desktop_main.py` and Rust release wrapper manage loopback backend; PostgreSQL remains separately configured; packaged lifecycle untested |
| Browser | Node 24.18.0, npm 12.2.2, Playwright 1.65.1, pinned cached Chromium, SwiftShader | Separate browser binary/cache; no hardware GPU or Tauri WebKit qualification |
| Documents | Standard-library PDF/SVG, bundled `PanelFlow Grid 1` glyph module | No runtime system-font/external image dependency; unsupported glyphs fail explicitly |
| Independent PDF reader | Poppler 26.11.0 `pdfinfo` / `pdftotext` | Test tools only; other readers/printers untested |
| Persistence | PostgreSQL CREATEDB account, fresh fixture-owned databases and temporary managed assets | Never initialize/migrate development data for these checks |

Clean-install/upgrade, signatures, native runtime notice inventory/redistribution,
packaged worker/sidecar shutdown and hardware WebGL evidence remain outstanding.
The D04 qualified electrical review remains deferred under the prerequisite human
override; this software acceptance neither supplies nor expands that approval.
