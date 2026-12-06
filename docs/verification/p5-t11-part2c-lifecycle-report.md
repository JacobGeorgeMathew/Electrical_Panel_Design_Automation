# P5-T11 Part 2C · Desktop lifecycle and crash recovery

## Scope

The pilot remains the Arch Linux x86_64 AppImage. Part 2C builds on the Part 2B working tree at P5-T11 base `d9ba557db9327f2872024ca785281e652776e6ca`. It keeps port 8731, the Part 2A PostgreSQL profile and schema, and the separately installed FreeCAD 1.0.2 runtime. Part 2A and Part 2B release files and CAD acceptance evidence are retained separately.

## Lifecycle audit and ownership

Part 2B spawned the packaged sidecar through Tauri's shell plugin. Python bound port 8731 independently, and the frontend checked an unauthenticated `/ready` response before bootstrapping the launch-specific mutation session. Tauri dropped its sidecar stdin handle when it exited. The backend asked Uvicorn to shut down, and the queue consumer cancelled active workers and joined its thread. Python's bounded workload workers used separate Linux sessions. Their native FreeCAD subprocesses inherited the worker's process group. A desktop or backend crash could interrupt this cleanup path.

Part 2C assigns ownership as follows.

| Owner | Resource and responsibility |
| --- | --- |
| Tauri main window | Obtains the owner-only `desktop.lock` in the application's profile directory and binds `127.0.0.1:8731`. It keeps both resources through the session and gives the trusted window a per-launch proof. WebKit verifies the proof before it mounts the workspace or requests a mutation credential. |
| Linux supervisor in the AppImage executable | Inherits the lock and listener descriptors and starts the packaged sidecar on that already-bound listener. It monitors a dedicated Tauri stdin pipe. On EOF it closes the backend's stdin and observes the actual backend exit status. Linux reparents orphaned descendants to this supervisor, including detached worker sessions. The supervisor reaps them during normal service and during final cleanup. |
| Backend sidecar | Stops taking durable jobs when the supervisor's pipe closes. An active job may finish under its existing workload budget. Uvicorn has five seconds to drain request tasks. The supervisor allows up to 140 seconds for backend exit, then signals and reaps only its owned children. |
| Bounded Python workload | Starts a separate session and runs the native subprocesses in that group. The backend uses the worker's waitable child identity when signalling and reaping the group. Native scratch files live within the worker's isolated workspace. The supervisor removes its launch scratch directory after the tree has exited. |
| PostgreSQL | Keeps the existing database-clock lease expiry and rotating owner/token fence. Only supported CAD exports and recompute previews are recovered automatically by the desktop queue. A preview still requires explicit acceptance. An expired unsafe or exhausted attempt is terminal. A stale token cannot attach output, and prior saved metadata and files remain independently verifiable. |

Two profiles can have separate locks. One release instance can own the fixed listener at a time. A second profile sees a port-collision error. A second launch of the same profile sees a profile-in-use error. A failed bind performs no HTTP exchange with the existing listener. A crash leaves the lock file on disk for safe reuse after the kernel releases its lock. Lifecycle PIDs, exit status, and controlled error codes are available on the launch terminal's stderr. Launch credentials stay out of the lifecycle diagnostics.

## Candidate and verification

The release procedure is `backend/.venv/bin/python backend/tools/build_linux_release.py`. The Part 2C output has its own `frontend/src-tauri/target/p5-t11-part2c-lifecycle/release/bundle/appimage/` directory. The corresponding release metadata records the build inputs and the AppImage and sidecar digests. The pilot's ordinary database and optional FreeCAD installation procedures are documented separately. [Database and release setup](p5-t11-part2a-release.md) · [Native CAD installation](p5-t11-part2b-native-install.md)

| Release identity | Value |
| --- | --- |
| AppImage SHA-256 | `c03f9e5a97ec6ac229a56b8fc52a8290196c4e60ad76f99c183651062e1d40e1` |
| Extracted `panel-backend` SHA-256 | `a448dce1f632373439cbbd302ccebbe1c15ad118693006700f878c7d943e3ea4` |
| Build-input SHA-256 | `28df3eef4ffa149ebdc24c9f7b801686fdbee442d7e07586d78f439b22d14e16` |
| Target and size | `x86_64-unknown-linux-gnu`, 204,528,120 bytes |

The integration tests used a disposable PostgreSQL 18.7 cluster, dedicated test databases, isolated profile and scratch paths, and Xvfb for WebKit. Concurrent desktop launches used `AppRun` from the exact AppImage extraction. The AppImage launcher and packaged management commands were also exercised directly. Fault injection targeted PIDs identified by their ancestry in the isolated test launches, and scoped PostgreSQL connection failures to one disposable database's runtime role.

The queue regression harness now disposes of deliberately expired test attempts after checking their publication fences. The cases share one disposable database, so a deliberately expired attempt can legitimately be reclaimed by the next consumer. The renderer permission test now checks the new, exact IPC allowlist and the credential handoff at its new source location. Both sets keep their original assertions about ownership and authorization.

The first X11 harness selected a window by PID or by title. The corrected harness matches both before sending a close request and uses the packaged extraction for simultaneous launches. A separate test checks the AppImage entry point. The first broad backend run was stopped after it used the wrong FreeCAD reference directory. The reported broad run uses the verified runtime root.

### Automated regression coverage

| Suite | Result |
| --- | --- |
| Rust library | 3 passed, including per-directory locking and bounded termination with an unrelated process left running. |
| Frontend | 200 Vitest tests passed. TypeScript and the production Vite build passed with a bundle-size advisory. |
| Full backend with PostgreSQL and the pinned runtime | 1,341 passed, 9 failed, and 31 skipped. The run collected tests before the harness corrections. Six worker cases and two recompute cases failed after an intentionally expired fixture job became eligible for the following test. The ninth failure was the old exact renderer permission assertion. All nine passed in the corrected focused runs. The whole suite was run once with the correct runtime root and was not repeated after the harness changes. |
| PostgreSQL job, stage, lease and publication fault tests | 62 passed after isolating fixture jobs. These include loss of the database connection between artifact attachment and transaction commit, rejection of stale tokens, and terminal handling of unknown expired export intents. |
| Local session and source provenance | 28 passed after updating the permission assertion. Historical source attestations remain independently hashed. |
| Final extracted AppImage lifecycle matrix | 11 passed. The test suite observed owned PIDs, backend exit, port and lock release, worker and lease state, and the integrity of previously saved files in the relevant cases. |
| Final AppImage WebKit smoke | 1 passed in Xvfb. The first launch displayed database setup and the configured second launch displayed the project dashboard. The initial run used an unavailable OCR model. The retry set `PANEL_PART2A_OCR_LANGUAGE=afr` and kept the original screen assertions. |
| Chromium browser coverage | Full software-WebGL run recorded 15 passed and 3 failed. The proposal and undo case passed in the first focused retry. Both recompute cases timed out again while other suites were running. They passed with their original assertions and timeouts in the final isolated rerun after the other suites finished. |

The broad backend run skipped opt-in packaged and desktop cases, supplemental native reference cases, and timing benchmarks. The lifecycle tests, packaged setup/save/reopen, AppImage CLI, and managed CAD regression cases ran separately on the rebuilt AppImage. The supplemental native reference cases, timing benchmarks, and remaining Part 2A setup permutations were outside those reruns.

### Packaged lifecycle and CAD evidence

The final extraction passed simultaneous startup, same-profile lock rejection, separate-profile collision, development-backend collision, an unrelated listener receiving zero HTTP requests, failed launch after lock acquisition, rapid relaunch, and restart after desktop and backend crashes. The unresponsive sidecar case reached the full 140-second shutdown deadline. It confirmed actual process exit and release of port 8731 and the profile lock.

Closing during a historical STEP export allowed the owned worker to finish. The test then killed the owned sidecar while the current export was active, observed the worker tree exit, verified that the incomplete artifact remained pending with no storage key, and confirmed the historical STEP digest still matched. After expiry of the interrupted lease, the reopened profile completed the current export under a fresh token on attempt two. Both packaged results reopened independently and had the accepted solid counts.

A separate test killed the Python parent of an active FreeCAD process. The native process exited, the failed job cleared its lease without attaching a STEP file, the earlier GLB still matched its saved hash, and the desktop continued using the same verified backend identity.

The database outage test disconnected the disposable runtime login during STEP work. Normal desktop close reaped the worker and released the lock and port. The interrupted output had no storage key and the job retained its unexpired lease. After connectivity was restored and the lease expired, the next launch completed the export on attempt two. The packaged recompute crash test likewise recovered on attempt two, returned a review-only candidate, and preserved the saved document and snapshots before and after recovery.

The source CAD oracle reran against the verified runtime and persisted prior artifact hashes. Both cases independently reopened valid geometry, retained semantic occurrence identities and millimetre units, and passed the **0.05 mm** bounds and **max(10⁻⁶ mm³, 10⁻⁶ × original volume)** volume tolerances.

| CAD acceptance case | Solids | Native assembly bounds in mm | Export and reopened volumes in mm³ |
| --- | ---: | --- | --- |
| Historical | 896 | `[0, 0, 0, 800, 1000, 345]` | `10486957.656727286` and `10486957.656727292` |
| Current | 908 | `[0, 0, 0, 800, 1000, 345]` | `10573780.788188776` and `10573780.788188778` |

The rebuilt AppImage's `cad verify` command also passed directly on a disposable managed installation. Its offscreen probe produced a 20 × 30 × 40 mm box and reopened one valid 24,000 mm³ solid in a separate process. During the concurrent extracted-sidecar regression run, the shutdown, database setup/save/reopen, and AppImage CLI cases passed. Two native submission requests exceeded the harness's five-second HTTP timeout. Both native cases passed on the same rebuilt AppImage in a focused rerun with their original assertions and timeouts. The initial candidate had passed all five cases in one run.

The new build metadata, test logs, JUnit records, WebKit screenshots, lifecycle PID traces, and CAD oracle are under `planning/task_reports/P5-T11/part2c-lifecycle/evidence/`.

The disposable PostgreSQL cluster was stopped after verification. It retains one fixture database from the interrupted preliminary run. Git diff checks passed, and the working tree is available for review.

## Pilot limitations and external acceptance

The fixed listener permits a single active release profile on a host. After a backend crash, closing and relaunching PanelFlow starts a new owner. A running database job can retain its lease until the PostgreSQL clock reaches its expiry, normally within 30 seconds of the last renewal. Only then can a fresh token be issued for a safe retry. If Linux has yet to reap an owned child after the shutdown deadline, the supervisor continues holding the lock and listener until the tree exits. The packaged checks used extract-and-run or the exact extracted launcher.

Independent physical-machine acceptance still needs a clean Arch Linux x86_64 installation with the actual AppImage, operator-provisioned PostgreSQL, and the separately supplied FreeCAD runtime. Exercise project creation, reopening and saved artifacts, STEP export and reopen, startup collisions, and normal and interrupted close. A genuine predecessor-to-current upgrade needs its own protected copy of the predecessor profile, database, and asset root, followed by the same reopen and integrity checks on the upgraded copy. The automated development-host evidence is separate from those acceptance runs.
