# P5-T11 Linux x86_64 actual-machine acceptance procedure

Status: **NOT RUN** until an operator records actual results below. This is a
procedure, not proof of installation, upgrade or hardware GPU support. Windows,
macOS and ARM are excluded. Use the approved Arch Linux x86_64 pilot target;
record exact distro/kernel/glibc, CPU/RAM, GPU/driver, display server and screen.

## Prerequisites and isolation

1. Record operator, date, source commit plus uncommitted patch digest, installer
   SHA-256, sidecar SHA-256, package version and previous package version/hash.
   A successful source build or Rust unit test is not an installed application.
2. Use a clean spare machine or clean OS image. Use a dedicated test OS account
   and a newly provisioned disposable PostgreSQL application database with the
   current additive migrations/catalog seeds. Never substitute a development DB,
   valuable project or real user's application-data directory. Keep credentials
   private; record configuration presence and authentication outcome, not URLs.
3. Install required Linux GTK3/WebKit2GTK/libsoup runtime packages appropriate to
   that exact distro, PostgreSQL client/runtime access, and the separately supplied
   pinned FreeCAD 1.0.2 / OCCT 7.8.1 Linux runtime. Verify the archive SHA-256
   `e00be00ad9fdb12b05c5002bfd1aa2ea8126f2c1d4e2fb603eb7423b72904f61`
   and configure backend `PANEL_NATIVE_RUNTIME`. FreeCAD is not bundled or approved
   for redistribution by this task. Record dependency versions/notices separately.
4. For an upgrade, obtain a genuine prior package plus its source/provenance and
   supported schema. If no predecessor installer exists, mark upgrade NOT RUN.
   Never manufacture a version bump or call a source reload an installed upgrade.
5. Preserve test-data backups and old package/evidence. Restore only the isolated
   test environment after completing the checklist. Do not delete shared assets.

## Clean install and PostgreSQL recovery

1. Install the candidate through its actual supported package/installer mechanism
   in the clean environment. Record install paths, owner/mode, desktop entry,
   launch command and all dependency errors. Launch through the documented
   AppImage entrypoint; record whether desktop integration is actually provided.
   The retained candidate is the portable AppImage, not a DEB/RPM. Check its
   SHA-256 against the attempt-02 metadata and set its executable bit for the
   dedicated account. Record whether normal FUSE launch or the candidate's
   supported `--appimage-extract-and-run` mode is used; availability of either
   mode must be measured on that clean host. The recorded archive extraction
   alone did not launch or install the application. Resolve/record the actual
   Tauri app-data directory for identifier `com.jacob.panelstudio`; keep it across
   the upgrade and distinct from the extracted package directory.
2. Verify the Tauri window, assets, local-session bootstrap and loopback backend
   readiness. Confirm the backend and worker are the packaged candidate, not an
   already running development server. Confirm non-loopback exposure is absent.
3. With the isolated PostgreSQL service unavailable, launch the application.
   `/health` should report process liveness; `/ready` must return 503/NOT_READY.
   UI operations must show a structured availability error, preserve drafts and
   avoid claiming generation succeeded. Record screenshot and diagnostic times.
4. Start only that isolated PostgreSQL service, wait for `/ready` 200/READY,
   reconnect the UI and submit actual recompute. Verify the same configured
   consumer resumes without being permanently disabled by startup unavailability.
   Stop/restart the isolated service again during an idle session; verify recovery
   and retained project/revision data. Do not stop the shared development service.

## Saved data and installed upgrade

1. In the predecessor build, save a test project with requirements, a working
   document and available immutable revisions/artifacts. Record project/revision
   IDs, lock/recovery versions, source hashes, artifact hashes/bytes and editor
   state. Use only the documented prototype method/catalog envelope. Unresolved
   engineering approval cannot be bypassed through the ordinary Publish UI.
2. Quit the predecessor. Back up the isolated DB and managed asset directory;
   install the candidate over it through the intended upgrade mechanism.
   Apply only documented additive migrations to this backed-up disposable DB.
3. Launch and reopen existing projects. Verify saved IDs/units/geometry and exact
   historical artifact bytes. No automatic regeneration/rerouting is allowed on
   reopen. Verify optimistic conflict handling, retained unsaved edits and explicit
   recovery/discard behavior. Preserve the printed source UUID on frozen drawings.

## Native CAD, sidecar and process lifecycle

1. Import the approved synthetic mm STEP coupon through the catalog import
   capability (backend import requires model identity and confirmed origin).
   Verify new DRAFT model version, dimensions and verified managed assets. It must
   not silently replace project geometry. The current workspace has no generic
   project STEP-import UI; record the actual supported API/catalog workflow used.
2. Export STEP from eligible current and historical saved revisions. Verify actual
   READY/FAILED status, then independently reopen STEP in a fresh pinned process.
   Compare units, exact solid/semantic counts, validity, parents, per-feature
   bounds and volumes with the saved declaration and PDM. Bound error ≤0.05 mm;
   volume error ≤max(1e-6 mm³, original×1e-6). GLB uses metres via .001 and is a
   preview, not a BREP. Use the versioned reference/evidence packet as the oracle.
3. Open PDF/SVG in the installed reader; verify three A3 sheets, complete pin
   labels/IDs and printed source revision. Panel drawings are envelopes, excluding
   projecting door hardware/wire-solid detail; do not equate their total bounds
   to the complete native assembly. Print at 100% if checking sheet scale.
4. Exercise missing runtime, missing/corrupt test asset and invalid/unsupported
   sweep inputs in isolated copies. Require explicit errors, no partial artifact
   attachment, no rewritten prior revision and no unrestricted routing fallback.
5. During a real recompute/native job, cancel and retry; verify terminal state,
   no duplicate submissions and retained local edits. Close the Tauri window while
   a child worker is active. Inspect the owned sidecar/child process IDs before
   and after; require graceful shutdown and no orphan native process group.
6. Relaunch the installed app. Verify prior saved data and artifacts reopen,
   queued/expired work follows lease recovery, and no failed job is presented as
   completed. Repeat launch/close at least three times and record process/resource
   observations; do not infer absence of leaks from one clean shutdown.

## Hardware WebGL

1. Use the actual Tauri webview and physical GPU/driver. Record renderer/vendor
   diagnostics and verify hardware acceleration. SwiftShader, llvmpipe, software
   Mesa, mocked contexts and a VM without verified GPU access do not count.
2. Open the recorded design, verify rendering, component picking/shared selection,
   drag/undo/redo, inspector coordinates, orbit/zoom/fit and resize/fullscreen.
   Compare saved PDM and selected IDs, not only visible mesh movement.
3. Run real recompute, review/apply explicitly, and verify rendering updates from
   the returned document. Check cancellation, errors, reloading during a job and
   reopening saved data. Record console/WebGL errors and screenshots/video.

## Operator record and final gate

| Check | Result (PASS / FAIL / NOT RUN) | Operator/date/evidence |
| --- | --- | --- |
| Clean installed launch/dependencies/permissions | NOT RUN | |
| Installed upgrade and preserved data/history | NOT RUN | |
| PostgreSQL unavailable/start/recovery | NOT RUN | |
| Installed Tauri → sidecar → native worker/export/reopen | NOT RUN | |
| Tauri window close during active job/no orphan processes | NOT RUN | |
| Installed Tauri hardware WebGL picking/drag/camera/model update | NOT RUN | |

Automated source/frozen-process checks and Chromium renderer checks are recorded
separately in [attempt 02](../../planning/task_reports/P5-T11/attempt-02.md).
They do not fill these operator/installed-application rows. Chromium's opt-in
hardware run uses `PANEL_E2E_HARDWARE_WEBGL=1 npm run test:e2e`, attaches renderer
diagnostics and rejects software fallback; its result must be reported with its
browser/driver scope, without implying Tauri WebKit qualification.

Retain exact commands/exit statuses, package hashes, expected/actual dimensions,
diagnostic logs, screenshots, failures and skipped steps in a new evidence
directory. The authorized human reviewer decides acceptance after reviewing
these results and the automated packet. This procedure grants no engineering,
manufacturing, standards or runtime redistribution approval.
