# P5-T11 Part 2B Phase B · Native runtime evidence

## Scope

Phase B builds on the Part 2A working tree and its P5-T11 base commit `d9ba557db9327f2872024ca785281e652776e6ca`. The pilot remains Arch Linux x86_64. This phase adds the optional native runtime provisioning and capability gate. Desktop instance ownership, listener ownership, shutdown supervision, and lease recovery are later lifecycle work.

## Runtime and integrity

The [official release page](https://github.com/FreeCAD/FreeCAD/releases/expanded_assets/1.0.2) lists the Linux x86_64 Conda Python 3.11 AppImage and SHA-256 `e00be00ad9fdb12b05c5002bfd1aa2ea8126f2c1d4e2fb603eb7423b72904f61`. The archive checked locally contains FreeCAD 1.0.2 and OCCT 7.8.1. Inspection found the installed `freecadcmd` and its `Part`, `Import`, and `MeshPart` extensions to be x86-64 ELF. Its runtime includes `libFreeCADApp`, `libFreeCADBase`, `libpython3.11`, `TKDESTEP`, `TKernel`, Qt5 Core, Xerces-C, FreeType, and the Qt offscreen plugin. The host supplies the ELF loader, glibc, Bash, and standard file utilities. A clean-host minimum dependency floor remains unverified.

The packaged manifest `backend/app/geometry/freecad-1.0.2-linux-x86_64.json.gz` was generated from a fresh checksum-verified extraction. It covers **41,489 entries**, their types, owner executable permissions, relative symlink targets, and SHA-256 for each regular file. Its SHA-256 is `141d9c5bb3820aa34679a0043ec6f74bbec4e7234b2cd8b31585205593175e0b`. Installation validates the entire tree and makes it read-only before running the probe. A writable test extraction accumulated embedded Python bytecode, which the manifest correctly rejected. The successful managed installation passed the probe without changing the tree.

Installation activates a verified generation with an atomic pointer replacement. The integrity receipt and metadata fingerprint let an unchanged managed tree skip full content hashing during routine capability and worker checks. Changed metadata triggers content verification. `cad verify` and the GUI verification action request a full check. The capability probe is independent of database readiness and caches its result per runtime identity. The source documentation and operator instructions are in the [installation guide](p5-t11-part2b-native-install.md).

## Candidate build

The release procedure remains `backend/.venv/bin/python backend/tools/build_linux_release.py` after installing the locked frontend and desktop build dependencies. The build writes the Phase B AppImage, checksum file, and tool/source manifest to `frontend/src-tauri/target/p5-t11-part2b-native/release/bundle/appimage/`. This preserves the Part 2A output directory. The release checks verified the staged sidecar, the complete embedded PyInstaller payload, the native manifest resource and the final AppImage checksum.

| Identity | Value |
| --- | --- |
| AppImage SHA-256 | `76fdec7ae37cd0b2c956c84b75a33956c8e8d728d9ffa5505079bad888fd92af` |
| Embedded `panel-backend` SHA-256 | `38f9ce3c05651e8759cf89a1d9922e404a5c2b7763d6d998e2c4a9b15e7ff85e` |
| Build input SHA-256 | `ab18705642e08bdd7ae930c92640c19c1b8d35cd5ccc93f70a87f35c35b5319b` |
| Target and candidate size | `x86_64-unknown-linux-gnu`, 204,499,448 bytes |

## Verification results

| Check | Result |
| --- | --- |
| Runtime provisioning, cache, and capability fault injection | 19 passed. Covered absent runtime, bad archive hash and structure, incomplete extraction, missing or changed executable and library files, wrong architecture and version, invalid symlinks, interrupted activation, offscreen, STEP export and reopen failures, and sanitized error responses. These are controlled failure cases. |
| Focused backend, CAD and provenance | 50 passed, 5 skipped with PostgreSQL disabled. The PostgreSQL-dependent native cases were included in the later native suite. The isolated provisioning run above repeats 19 of these checks. |
| Native CAD, STEP, artifact persistence and both acceptance cases with PostgreSQL | 51 passed. Used the same official archive and pinned extracted tree, with a disposable PostgreSQL 18.7 cluster. |
| Frontend | 197 Vitest tests passed. TypeScript and the Vite production build passed with a chunk-size advisory. Chromium passed four targeted artifact, desktop label, and local-session tests. |
| Rust and package build | The Rust library test passed. Tauri built the production AppImage, and the release check matched the exact extracted sidecar to the staged sidecar SHA-256. |
| Actual AppImage management commands and its extracted sidecar | `cad verify` returned `UNAVAILABLE` for a blank runtime directory. `cad install` rejected a bad archive checksum. The end-to-end test passed on the identical AppImage after a test-harness tuple unpacking fix. It launched the AppImage management commands outside the source checkout, installed and verified the actual upstream archive, and exercised both capability endpoints on the extracted sidecar. |
| Packaged CAD and Part 2A regression checks | Three passed on the initial package run. They covered existing native export and saved reopen, the parent-pipe shutdown path during an active job, and blank-database setup followed by runtime save and reopen. |

The packaged capability probe exported a 20 × 30 × 40 mm box, generated a preview mesh, and reopened one valid solid in a fresh FreeCAD process at the expected 24,000 mm³. The API rejected new STEP requests before installation and after an executable-permission change in the disposable runtime. GLB remained downloadable before installation, and the previously saved STEP files remained byte-identical and downloadable after damage. The test also exercised the explicit API verification action while the same sidecar remained running.

The first packaged run recorded one failure when its test treated the fixture’s `(process, client)` return value as the client. The isolated rerun corrected the fixture use and passed against the same release candidate. Pytest also emitted a Starlette `TestClient` deprecation warning. Logs, JUnit XML, checksums, and the new CAD evidence are under `planning/task_reports/P5-T11/part2b-native/evidence/`. The disposable PostgreSQL databases were removed by their fixtures. The test cluster was stopped after checking that only the PostgreSQL system databases remained.

## Historical and current CAD oracle

| Panel case | Solids and matching feature occurrences | Native assembly bounds in mm | Export volume in mm³ | Reopened volume in mm³ |
| --- | ---: | --- | ---: | ---: |
| Historical | 896 | `[0, 0, 0, 800, 1000, 345]` | 10,486,957.656727286 | 10,486,957.656727292 |
| Current | 908 | `[0, 0, 0, 800, 1000, 345]` | 10,573,780.788188776 | 10,573,780.788188778 |

Both cases exported and reopened valid geometry in distinct processes with matching semantic occurrence identities and millimetre STEP units. The existing comparison used **0.05 mm** for bounds and **max(10⁻⁶ mm³, 10⁻⁶ × original volume)** for volume. The cabinet enclosure bounds were `[0, 0, 0, 800, 1000, 300]` mm in each case. The oracle checked source artifact bytes, saved revision identity and head stability, and the SHA-256 of the returned assembly, STEP, preview, and verification files against persisted metadata. The extracted packaged sidecar independently exported and reopened both panel sizes and verified the downloaded STEP hashes.

## Remaining work

The full backend and full browser suites were outside the focused reruns. The AppImage management command and sidecar were exercised locally, and browser coverage ran in Chromium. Packaged WebKit interaction on an independent physical Arch laptop, installation on other distributions, and a genuine predecessor-to-current upgrade remain unverified.

The next lifecycle work is profile-scoped single-instance startup, fixed-port collision detection and desktop-owned backend identity, bounded shutdown and owned process cleanup, and lease fencing and interrupted-job recovery. Review Phase B before beginning that work.
