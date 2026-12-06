# P5-T11 Linux desktop evidence addendum — attempt 03

This addendum preserves the [attempt-02 procedure](phase-5-linux-desktop-procedure.md)
and its frozen result claims. Use the [attempt-03 report](../../planning/task_reports/P5-T11/attempt-03.md)
for current observations. Human acceptance is pending. Arch Linux x86_64 is the
bounded pilot target; Windows, macOS, ARM and untested Linux distributions are
excluded from support claims.

## What this session can establish

The retained AppImage was copied into a private portable installation and run on
the actual Arch host, with isolated XDG directories, a private Unix-socket-only
PostgreSQL cluster and the separately installed pinned native runtime. Native
mouse/keyboard input operates the real Tauri/WebKit window. Inspector reads,
screenshots, DRM process counters and independent database reads supply evidence;
they do not replace the application or inject mocked geometry/WebGL.

This is an existing development host, not a clean OS installation. The earlier
0.1.0 attempt-02 candidate is not a genuine supported predecessor release. Its
replacement/reopen and verified backup are data-continuity evidence only.

## Necessary desktop correction

The original installed WebKit scene was blank: the release CSP rejected Troika's
blob worker. The candidate now bundles Kenpixel from the locked Three.js package
and uses Troika's supported main-thread text builder. Release CSP remains
unchanged. Geometry, PDM units, exports, generator pins and backend bytes are
unchanged. The font notice ships in the frontend public assets.

The browser regression retains the release worker/font/default directives. It
adds a nonce only for Vite's development inline React-refresh bootstrap, which
does not exist in the packaged release. Installed WebKit is checked separately
under its unmodified release policy.

## Remaining operator procedure: clean OS

1. Obtain a clean spare Arch x86_64 machine/image and a dedicated QA account.
   Record distro, kernel, glibc, Intel/other actual GPU driver, display stack,
   PostgreSQL and GTK/WebKit/libsoup versions. Do not reuse valuable user data.
2. Copy the fixed candidate listed in `evidence-attempt-03/candidate-replacement.json`.
   Its SHA-256 is `041a0daf87c17b382193de5d2a46ab255e1d4f4469b39bc4965ffbb2a7786bdd`.
   Verify with `sha256sum` and make only that copy executable with `chmod u+x`.
   Use the portable AppImage entrypoint; record whether FUSE launch works or the
   supported `--appimage-extract-and-run` mode is needed. Desktop-menu integration
   is not implied by copying a portable AppImage.
3. Provision only a disposable application PostgreSQL database. Supply private
   `DATABASE_URL` and `PANEL_NATIVE_RUNTIME` in the application's launch environment;
   do not print credentials. The application does not install/start PostgreSQL
   or automatically migrate it. Its frozen sidecar has no migration CLI.
4. For intended setup, use the matching source/backend environment from `backend/`:
   `.venv/bin/python -m app.persistence.manage initialize`, then `import-legacy`,
   `seed-constraints`, and `status`. Record each full command, timestamp and exit.
   Verify the actual current Alembic head against source rather than historical
   migration numbers in older documentation.
5. Install the separately supplied pinned FreeCAD 1.0.2 / OCCT 7.8.1 runtime; verify
   the archive SHA-256 in the original procedure. Redistribution remains deferred.
6. Execute every clean-install, startup-with-PostgreSQL-unavailable, recovery,
   native export/reopen, shutdown and hardware-interaction item in the original
   procedure. Save window screenshots, backend/native logs, renderer/DRM evidence,
   IDs, artifact hashes and original command exits. A software-rendered context
   cannot qualify hardware acceptance.

## Remaining operator procedure: genuine upgrade

1. Obtain an actual previously supported installer, its source/provenance and
   compatible schema. No tagged/predecessor package was found during this session.
   Do not relabel the attempt-02 candidate or rebuild an arbitrary old commit as
   a supported release. If none exists, the authorized owner must explicitly
   decide the upgrade baseline/scope; this agent cannot waive the criterion.
2. In an isolated predecessor installation, save requirements, working geometry,
   eligible immutable revisions and exact CAD artifacts through supported paths.
   Record stable IDs, revisions, units, snapshot/asset hashes and recovery state.
3. Close the predecessor. Make `pg_dump --format=custom` and application-data
   backups. Independently `pg_restore --exit-on-error` into another disposable
   database and verify all rows/assets before any migration or replacement.
4. Replace the package using its intended upgrade procedure. Keep the original
   backed-up profile/database; apply only reviewed additive migrations through
   the matching backend management command. Record before/after Alembic versions.
5. Reopen projects without regeneration. Compare IDs, document/PDM hashes and
   original CAD/drawing bytes; independently reopen STEP. Repeat real hardware
   picking, dragging, camera, recompute, restart and worker cleanup checks.

## Handoff

Keep attempts 01/02 and this packet immutable after sealing. Record future
operator results in attempt 04 or the next unused attempt number. Use the
controller's authorized workflow for intake/review; do not edit state/history or
invoke an acceptance override on behalf of a reviewer. P5-T11 remains
PARTIALLY_COMPLETED while either mandatory platform check is missing.
