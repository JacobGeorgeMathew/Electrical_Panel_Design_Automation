# P5-T11 Part 2A release evidence

## Scope and root cause

The implementation starts at P5-T11 checkpoint `d9ba557db9327f2872024ca785281e652776e6ca`. The release target is Arch Linux x86_64, AppImage, and PostgreSQL 18. The production wrapper still starts a local FastAPI sidecar, and PostgreSQL and FreeCAD remain independently supplied services or runtimes.

Tauri's `externalBin` originally resolved to `frontend/src-tauri/binaries/panel-backend-x86_64-unknown-linux-gnu`. At audit time that local ignored file was executable and zero bytes. Neither the Tauri hook nor CI built or validated a sidecar. The Tauri hook built only the frontend. The separate root `src-tauri/binaries` directory was irrelevant to the active bundle. Attempt 03 used an absolute `externalBin` override to stage a known binary, so its success did not validate ordinary staging. The exact command that created the original empty local file was not recorded. The underlying failure was a missing build-to-stage dependency and verification gate.

The [release and setup procedure](p5-t11-part2a-release.md) describes the new build, packaged setup, profile handling, operator prerequisites, and repeatable verification. Part 2A adds a separate current-source attestation. The P5-T11 attempt-02 source manifest and frozen design observations were preserved.

## Native CAD preparation for Part 2B

| Item | Verified dependency or current behavior |
| --- | --- |
| Pinned runtime | FreeCAD **1.0.2**, OCCT **7.8.1**, Linux x86_64 Conda AppImage with CPython **3.11**. Archive SHA-256 `e00be00ad9fdb12b05c5002bfd1aa2ea8126f2c1d4e2fb603eb7423b72904f61`. |
| Files and entry point | Original archive and its extracted `squashfs-root/AppRun` and `squashfs-root/usr/bin/freecadcmd`. `PANEL_NATIVE_RUNTIME` selects the absolute runtime root. The backend also embeds its fixed `native_entry.py` script in the sidecar. |
| Embedded modules | The script imports `FreeCAD`, `Part`, and `Import`. They provide native geometry construction, validation, STEP import/export, and fresh-process reopening. System Python module installation is unnecessary for the supplied runtime. |
| Shared libraries | ELF inspection identifies `libFreeCADApp`, `libFreeCADBase`, `libpython3.11`, `Part.so`, `Materials.so`, OCCT `TKernel` and `TK*` geometry, BREP and STEP libraries including `TKDESTEP`, Qt5 Core, Xerces-C, FreeType, `libstdc++`, `libgcc_s`, and glibc among direct dependencies. Preserve the complete runtime tree for transitive dependencies and Qt plugins. The host dependency floor still needs clean-machine measurement. |
| Runtime validation | The existing launcher hashes the archive, `AppRun`, and `freecadcmd`. It runs with `QT_QPA_PLATFORM=offscreen`, a private working directory and configuration, a restricted environment, and the existing bounded worker. A current-host probe confirmed the expected versions and a zero exit status. |
| Distribution | Supply the pinned runtime separately. The PanelFlow AppImage includes the backend entry script and no FreeCAD installation. Part 2B owns runtime installation, broader compatibility probes, UI capability reporting, and redistribution review. |

## Verification results

### AppImage build

`backend/.venv/bin/python backend/tools/build_linux_release.py` completed. The candidate is `electrical-panel-design-frontend_0.1.0_amd64.AppImage` under `frontend/src-tauri/target/p5-t11-part2a/release/bundle/appimage/`. It is 203,008,504 bytes. The neighboring manifest records the full build command, tool versions, source and package digests, installed Python package versions, and target architecture. The base Git revision is `d9ba557db9327f2872024ca785281e652776e6ca`. The source digest includes the Part 2A working-tree changes.

| Identity check | SHA-256 |
| --- | --- |
| Source digest | `6f8cadb9c49ca5f35c7055a6106b082c40092f26a894c9458f2e9b9b395fa2ca` |
| Staged sidecar | `3b8297bb4aa1be2c1dca9ec581dc69fc39f241fd6586f9383bed7f6e7b24a3c1` |
| AppImage-extracted sidecar | `f3d1a00bbb430653005a012f0afeaea518da412290fd07eb55dd51b29164db02` |
| Matching full PyInstaller payload | `5fe4a1a007a888ab18ffd2b383ac0e672c0cf5fe19117aad1418df48e48b42aa` |
| Final AppImage | `c0b7cf45ee42cd8c17fe5809320fca000d286a518bed03152b5909c298940831` |

`sha256sum -c` passed. The build rejected missing, empty and wrong-architecture staging inputs in validation checks. It rejected an intermediate AppImage when the source changed mid-build, before emitting an attestation. The initial sandbox build reached LinuxDeploy and failed there. The approved host-tooling build completed. The final script validated the ELF and dependencies and compared the complete embedded sidecar payload before probing the extracted binary independently.

### Database and packaged sidecar

The final AppImage and its independently extracted sidecar were tested using a private PostgreSQL 18.7 cluster with a Unix socket and disposable databases. Each packaged case used a distinct non-superuser database owner and restricted runtime login. The package ran its management command from an isolated working directory without source dependencies. A test against the early custom-setting implementation found that the owner could not set the profile identity. The delivered migration replaces that mechanism with `desktop_profile_binding`. The read-only runtime grant and both profile mismatch checks passed. The generated SQLAlchemy mapping was compared byte-for-byte against the generator output, and the original frozen baseline manifest matched the generator's baseline output in the isolated copy.

| Case | Observed result on the final artifact |
| --- | --- |
| Missing setup and blank database | Readiness and project access rejected before setup. Packaged Alembic and catalog setup completed. Normal readiness succeeded afterward. The initial project list was empty. |
| Partial initialization and existing current database | A fixture at `0008_jobs` migrated forward and verified. Repeated setup on the current database preserved the existing profile ID, project, document, and saved artifact bytes. |
| Unversioned frozen baseline and explicit demos | The packaged baseline check and forward migrations succeeded. Demo projects appeared only when setup was called with `--sample-projects`. |
| Unsupported newer schema | Setup refused the synthetic unsupported head, left its schema version unchanged, and wrote no local profile. |
| Interrupted setup | Setup was terminated while catalog work was blocked. Status reported incomplete. A retry with the same database and asset root completed and verified. |
| Incorrect profile pairing | Changing the asset marker or database binding independently blocked desktop startup. The runtime login could read the profile binding but could not modify it or immutable component rows. |
| Restricted runtime workflow | Created and saved real project requirements, completed and accepted recompute, saved the working document, then reopened it with its exact content hash. A synthetic historical revision exercised managed GLB retrieval and exact bytes across restart. |
| Native CAD and shutdown | Restricted runtime imported the native test coupon into a new draft catalog model. The existing packaged sidecar tests verified STEP export and independent reopening, saved revision reopen, and active-job EOF shutdown. |

The final PostgreSQL migration, seed, and catalog subset passed **4/4** after updating the existing exact schema expectation to include the new table. The previous row-byte comparison, empty-new-table checks, and Alembic metadata comparison remain in force. This exercised synthetic schema history in isolated databases.

The final package run passed **11/12** on its first pass. The remaining GUI case passed on retry against the identical AppImage. The GUI harness needed an OCR target recognised by its installed language data, an explicit X11 close event on Xvfb, and a port probe that tolerates closed sockets in `TIME_WAIT`. The passing retry captured both the missing-profile screen and the configured project dashboard, verified readiness codes, closed each window, and confirmed the sidecar listener disappeared. This covers **12 package cases across the main run and retry**. GUI rendering in Xvfb establishes the local first-launch and close flow. Installed hardware WebGL is a separate acceptance check.

### Regression runs

- Frontend unit tests passed **196/196**, the production build passed with the existing large-chunk advisory, and the Rust library test passed **1/1**.
- The broad backend run started during implementation and reported **1,108 passed, 227 skipped, 3 failed**. Two provenance checks ran against the old attestation. The final provenance subset passed **7/7**. The isolated retry of the stage-equivalence failure passed. The full backend suite was not rerun at the final snapshot.
- The broad isolated PostgreSQL and CAD regression run reported **90 passed, 2 failed**. Both historical STEP acceptance cases passed on the final source when rerun after the release build and packaged-worker tests. Their original geometric and numerical checks were retained.
- Chromium E2E reported **15 passed, 3 failed** during the concurrent build and regression run. The automatic proposal and two durable recompute cases passed **3/3** on retry with the original assertions and timeouts. The retry used the normal software-browser profile and did not qualify installed WebKit hardware acceleration.

Logs, JUnit reports, package metadata and GUI captures are in the new [Part 2A evidence directory](../../planning/task_reports/P5-T11/part2a/evidence/). Before shutdown, the private PostgreSQL cluster contained only `postgres`, `template0`, and `template1`. The isolated server stopped cleanly. Git diff checks passed. No commit, push, or historical evidence edit was made.

## Release status and Part 2B

Part 2A supplies the Arch x86_64 candidate and its setup and release tooling. A separate PostgreSQL operator still provides the database and the two logins. Users run the AppImage's `db setup` command from a terminal and restart the GUI after it reports ready. The pilot verification used AppImage extract-and-run. Independent physical-machine installation, normal FUSE launch on a clean host, and a genuine predecessor-to-current installed upgrade remain unverified.

Part 2B remains the separate pinned FreeCAD provisioning and capability effort. It should verify the archive and extracted executables, check host shared-library compatibility, probe FreeCAD and OCCT offscreen, expose distinct native capability messages and an actionable recovery path, and qualify native export/reopen on the supported physical laptops. The runtime remains separately supplied pending any redistribution review. The release also still needs the broader desktop lifecycle and physical platform gates identified in Part 1.
