# 4 · Important files, functions and code tours

[Learning index](README.md) · [Architecture](01_ARCHITECTURE.md) · [Repository map](03_REPOSITORY_MAP.md)

Open the linked files and search for the names in the middle column. Follow the data passed between the functions and compare the backend contract with the matching frontend type. This is easier than reading each file from top to bottom.

## Startup and project creation

| File | Read these names | What to follow |
| --- | --- | --- |
| [main.tsx](../../frontend/src/main.tsx), [App.tsx](../../frontend/src/App.tsx), [MainApp.tsx](../../frontend/src/MainApp.tsx) | `App()`, `MainApp()` | React mounts the loading page, waits for API readiness, and then uses the current project ID to show the dashboard or workspace. |
| [backend.ts](../../frontend/src/api/backend.ts), [localSession.ts](../../frontend/src/api/localSession.ts) | `waitForBackend()`, `requireVerifiedDesktop()`, `localCredential()` | Locate the API base, query `/ready`, validate the desktop launch identity when applicable, and obtain the local-session credential used for mutating requests. |
| [ProjectDashboard.tsx](../../frontend/src/pages/ProjectDashboard.tsx), [projectStore.ts](../../frontend/src/stores/projectStore.ts) | `ProjectDashboard()`, `createNewProject`, `openProject` | The form passes the panel type and metadata to the store. Opening uses project, working-document, and optional saved revision data to populate the workspace. |
| [client.ts](../../frontend/src/api/client.ts) | `request()`, `createProject()`, `fetchDocument()`, `fetchRevision()` | Inspect the central HTTP wrapper, timeout, cancellation, error normalization, and how concrete calls build paths. |
| [main.py](../../backend/app/main.py), [dependencies.py](../../backend/app/api/dependencies.py), [local_session.py](../../backend/app/security/local_session.py) | `create_app()`, lifespan, `get_database()`, `get_service()`, `LocalSession`, `LocalBoundary` | The app reads configuration, initializes database access and jobs, registers health/readiness and routers, and authorizes requests through the local boundary. |
| [routes_projects.py](../../backend/app/api/routes_projects.py), [project_service.py](../../backend/app/services/project_service.py) | `create_project()`, `ProjectService.create()` | Follow `POST /api/projects` from the supplied `ProjectCreate` model to the project record and initial working document. The site label is persisted in the project metadata along with the description. |
| [project_lifecycle.py](../../backend/app/services/project_lifecycle.py), [project_package.py](../../backend/app/services/project_package.py) | `opened()`, `recovery()`, `export()`, `duplicate()`, `import_project()` | Follow lifecycle rules for working data and identity. Inspect how import or duplication verifies the package and assigns or rebinds identities. |

Try watching the Network tab while opening the dashboard and an existing project. Find `/ready` first, then the list and document calls. Read a project's ID and document metadata from the response to see how subsequent requests identify their target.

## Working documents and operations

| File | Read these names | What to follow |
| --- | --- | --- |
| [ProjectPage.tsx](../../frontend/src/pages/ProjectPage.tsx), [useWorkspaceCommands.ts](../../frontend/src/components/workspace/useWorkspaceCommands.ts), [Questionnaire.tsx](../../frontend/src/components/requirements/Questionnaire.tsx) | `ProjectPage()`, `useWorkspaceCommands()`, `Questionnaire` | The same command definition drives Requirements, the toolbar, and Design menu. The questionnaire stores input edits and offers draft Save before generation. |
| [projectStore.ts](../../frontend/src/stores/projectStore.ts), [documentStore.ts](../../frontend/src/stores/documentStore.ts) | `setRequirementValue`, `saveCurrentProject`, `documentSave()`, `documentFields()`, `documentDraftFingerprint()` | The store turns editable values into a versioned request. The adapter maps successful document responses into editor state. The fingerprint detects changes in transient local drafts during asynchronous operations. |
| [routes_documents.py](../../backend/app/api/routes_documents.py), [document_service.py](../../backend/app/services/document_service.py) | `load_document()`, `save_document()`, `DocumentService.load()`, `DocumentService.save()` | The document PUT checks its target and version, saves input snapshots and configuration, and marks engineering stages dirty. |
| [document.py](../../backend/app/models/document.py), [documents.py](../../backend/app/persistence/documents.py) | `ResolvedDocument`, `SnapshotReference`, `snapshot_sha256()`, `DocumentRepository.load()`, `DocumentRepository.store()` | A stored document points to model snapshots by identity and digest. Loading reconstructs the aggregate and checks integrity and ownership before returning it. |
| [operationActions.ts](../../frontend/src/stores/operationActions.ts), [commandStore.ts](../../frontend/src/stores/commandStore.ts), [routes_operations.py](../../backend/app/api/routes_operations.py) | `proposeOperation()`, `commitPlacement()`, `applyHistory()`, `preview`, `commit`, `apply_history` | Trace a supported engineering edit such as a component move from gesture to a proposal and durable command. Read the undo/redo path to see how it is also versioned. |
| [registry.py](../../backend/app/services/operations/registry.py), [operations.py](../../backend/app/persistence/operations.py) | `preview_operations()`, `OperationBatchRepository.commit()`, `accept_generation()`, `apply_history()` | Handlers apply typed operations to a candidate. The repository checks the base and idempotency key and transactionally installs an accepted result. |
| [useProjectRecovery.ts](../../frontend/src/hooks/useProjectRecovery.ts), [projectRecovery.ts](../../frontend/src/stores/projectRecovery.ts) | `useProjectRecovery()` and the checkpoint helpers | Follow the recovery path for unfinished input or placement edits. Compare its recovery version and base with the main document save sequence. |

A useful trace is a saved placement move. In the browser, compare the display position during the gesture, the operation preview, and the saved PDM after commit. A durable change should survive reopening the project. Look for the same component ID and mounting-plate-relative context at every step. [Engineering operations](../ENGINEERING_OPERATIONS.md) · [Operation persistence](../architecture/operation-batch-persistence.md)

## Recompute and engineering stages

| File | Read these names | What to follow |
| --- | --- | --- |
| [jobStore.ts](../../frontend/src/stores/jobStore.ts), [JobProgress.tsx](../../frontend/src/components/workspace/JobProgress.tsx) | `submit`, `refresh`, `cancel`, `apply`, `pollDocumentJobs()`, `JobProgress()` | The store captures the saved base and a retry key, polls job status, and applies the reviewed result. The console presents stages, failures, and the Apply button. |
| [routes_jobs.py](../../backend/app/api/routes_jobs.py), [recompute_jobs.py](../../backend/app/services/recompute_jobs.py) | `submit()`, `status()`, `cancel()`, `public_job()` | Follow `POST /api/projects/{project_id}/design/recompute/jobs` through input fences to a durable queue record and see what the response exposes. |
| [jobs.py](../../backend/app/persistence/jobs.py), [runner.py](../../backend/app/jobs/runner.py), [worker.py](../../backend/app/jobs/worker.py) | `JobRepository.claim()`, `heartbeat()`, `recover_expired()`, `JobRunner.run_once()`, `StageExecutor`, `run_bounded()` | See who may resume or complete a job, how leases fence a worker, how the executor records evidence, and how subprocess work is bounded. |
| [recompute.py](../../backend/app/services/recompute.py), [scheduler.py](../../backend/app/services/stages/scheduler.py), [cache.py](../../backend/app/services/stages/cache.py) | `check_base()`, `materialize()`, `recompute()`, `IncrementalScheduler.run()`, `StageCache` | Load the accepted snapshot and catalog inputs, resolve exact pins, run the dirty closure, and reuse compatible stage results. |
| [contracts.py](../../backend/app/services/stages/contracts.py), [electrical.py](../../backend/app/services/stages/electrical.py) | `StageRegistry.invalidate()`, `requirements_stage()`, `calculations_stage()`, `selection_stage()`, `connectivity_stage()`, `schematic_stage()` | See how changing one input marks its downstream dependents. Follow selected component and terminal IDs into the electrical graph and schematic. |
| [requirement_engine.py](../../backend/app/services/requirement_engine.py), [calculation_engine.py](../../backend/app/services/calculation_engine.py), [functional.py](../../backend/app/engineering/functional.py) | `validate_requirements()`, `calculate_db_parameters()`, `build_db_cem()` | Study contract checks, prototype calculation assumptions, and how the functional intent becomes typed model objects. |
| [db_engineering_preview.py](../../backend/app/services/db_engineering_preview.py), [methods.py](../../backend/app/engineering/methods.py), [selection.py](../../backend/app/engineering/selection.py) | `run_db_preview()`, `assess_db_methods()`, `screen_demand()`, `select_feeders()` | Study an explicit engineering preview and its unresolved results. Follow pinned rules and catalog evidence into constrained feeder selection. |
| [physical.py](../../backend/app/services/stages/physical.py), [cp_sat_placement.py](../../backend/app/algorithms/cp_sat_placement.py), [duct_routing.py](../../backend/app/algorithms/duct_routing.py) | `enclosure_stage()`, `placement_stage()`, `ducts_stage()`, `routes_stage()`, `CPSATPlacementOptimizer.solve()`, `DuctRouter.route_layout()` | Choose an enclosure, place components within physical constraints, reserve ducts, and route through their connected network. A failed candidate can lead to another eligible enclosure. |
| [validation_engine.py](../../backend/app/services/validation_engine.py), [validation_report.py](../../backend/app/services/validation_report.py) | `validate_pdm()`, `validate_mounting_and_access()`, `build_validation_report()`, `aggregate_validation()` | Follow checks over geometry, references, routes, and required engineering evidence. Distinguish an individual check from the aggregate release decision. |
| [generation_proposals.py](../../backend/app/services/generation_proposals.py), [routes_design.py](../../backend/app/api/routes_design.py) | `propose_candidate()`, `conflicts()`, `apply_generation()`, `accept_generation_proposal()` | See how the candidate is retained and checked against newer input, existing stable IDs, and protected intent before explicit acceptance. |

The reference design implementation is [`DesignOrchestrator`](../../backend/app/services/orchestrator.py). Read its whole-design and physical paths alongside the stage scheduler to see the difference between an end-to-end calculation and dependency-aware recomputation. The [stage equivalence tests](../../backend/tests/test_stage_equivalence.py) compare corresponding outcomes using the repository's stated tolerances and reconciliation behavior.

## Cabinet geometry and saved CAD artifacts

| File | Read these names | What to follow |
| --- | --- | --- |
| [panel_assembly.py](../../backend/app/services/panel_assembly.py), [panel_geometry.py](../../backend/app/services/panel_geometry.py) | `PanelAssemblyEngine.ducts()`, `accessories()`, `assembly_bom()`, `assembly_geometry()`, `placed_component_geometry()` | The engine selects and places cabinet hardware using the saved physical model. The geometry module projects parts into boxes and cylinders for visualization and CAD output. |
| [routes_documents.py](../../backend/app/api/routes_documents.py), [Panel3DViewer.tsx](../../frontend/src/components/threeD/Panel3DViewer.tsx), [PanelAssembly.tsx](../../frontend/src/components/threeD/PanelAssembly.tsx) | `load_assembly_preview()`, `Panel3DViewer`, `PanelAssembly()`, `PrimitiveMesh()`, `WireMesh()` | The working viewer requests geometry at `/api/v1/projects/{project_id}/document/assembly-preview` for the saved PDM hash. The assembly renders the door and its hardware around a pivot. Electrical placements and wire meshes are drawn from the PDM. The historical view uses its selected revision's geometry. |
| [Layout2DViewer.tsx](../../frontend/src/components/layout/Layout2DViewer.tsx), [SchematicViewer.tsx](../../frontend/src/components/schematic/SchematicViewer.tsx), [schematicGraph.ts](../../frontend/src/components/schematic/schematicGraph.ts) | 2D and schematic viewer components | Compare the physical layout view with React Flow's schematic graph. Shared IDs let a component selected in one view be found in other views and the inspector. |
| [publish_service.py](../../backend/app/services/publish_service.py), [revisions.py](../../backend/app/persistence/revisions.py), [revision_reader.py](../../backend/app/services/revision_reader.py) | `validation_evidence()`, `publish()`, `write_revision()`, `RevisionReader.read()` | See the validations and version fences on publication, how outputs attach in a transaction, and how reopening retrieves frozen content. |
| [cad_engine.py](../../backend/app/services/cad_engine.py), [panel_features.py](../../backend/app/geometry/panel_features.py), [native_entry.py](../../backend/app/geometry/native_entry.py), [step_export.py](../../backend/app/geometry/step_export.py) | `generate_parametric_geometry()`, `export_freecad_script()`, `panel_assembly()`, `build_assembly()`, `export_assembly()`, `compare_reopened()` | Separate preview primitives and generated script output from native solid creation. The native job binds to a saved revision, exports STEP, reopens it independently, and checks the geometry before attaching files. |
| [ArtifactPanel.tsx](../../frontend/src/components/workspace/ArtifactPanel.tsx), [routes_cad.py](../../backend/app/api/routes_cad.py), [routes_assets.py](../../backend/app/api/routes_assets.py), [assets.py](../../backend/app/persistence/assets.py) | `ArtifactPanel()`, `queue_generation()`, `generation_status()`, `artifact_content()`, `AssetStore.put()`, `verified_path()` | Trace format availability and revision ID into the backend job, then follow a verified asset download. |
| [drawings.py](../../backend/app/documents/drawings.py), [bom_export.py](../../backend/app/documents/bom_export.py), [wiring_export.py](../../backend/app/documents/wiring_export.py) | `render_drawings()`, `parts_schedule()`, `bom_csv()`, `wiring_schedule()`, `wire_cut_csv()` | Study how a stable revision is projected into drawings, parts, and point-to-point wiring documents. |

Exercise the door toggle on a generated draft. The hinge pivot changes how the scene is rendered. The design document base, door occurrence IDs, and saved world-coordinate model remain stable. When studying native STEP quality, use the frozen reference cases and independent reopen tests. [3D workspace](../CAD_WORKSPACE.md) · [CAD acceptance evidence](../verification/phase-5-cad-acceptance.md)

## Desktop supervision and database setup

| File | Read these names | What to follow |
| --- | --- | --- |
| [Tauri main.rs](../../frontend/src-tauri/src/main.rs), [lib.rs](../../frontend/src-tauri/src/lib.rs) | `main()`, `run()`, `trusted_window()`, `desktop_launch()`, `local_session()` | Find the difference between starting the normal window, entering the supervisor, and forwarding `db` or `cad` commands to the packaged backend. |
| [desktop.rs](../../frontend/src-tauri/src/desktop.rs), [desktop_main.py](../../backend/desktop_main.py) | `lock_profile()`, `Launch::start()`, `Launch::shutdown()`, `supervise()`, `exit_when_parent_dies()`, `self_test()` | Track who owns the listener, proof handoff, stdin pipe, process tree, and shutdown. Follow the sidecar's version and dependency self-test through the release pipeline. |
| [config.py](../../backend/app/persistence/config.py), [manage.py](../../backend/app/persistence/manage.py) | `Settings.load()`, `alembic_config()`, `initialize()`, `main()` | These are the development configuration and maintenance paths. Inspect how `DATABASE_URL`, `PANEL_DATABASE_URL`, and `PANEL_DATA_DIR` become database and asset-store settings. |
| [desktop_profile.py](../../backend/app/persistence/desktop_profile.py), [desktop_setup.py](../../backend/app/persistence/desktop_setup.py), [desktop_roles.py](../../backend/app/persistence/desktop_roles.py) | `DesktopProfile.load()`, `setup()`, `readiness()`, `protect_database()`, `verify_role()`, `verify_grants()` | Follow packaged setup with a database owner and restricted runtime login. Check where the asset root and profile UUID are validated and bound to the database. |
| [native_management.py](../../backend/app/geometry/native_management.py), [native_runtime.py](../../backend/app/geometry/native_runtime.py), [native_capability.py](../../backend/app/geometry/native_capability.py) | `install()`, `resolve_runtime()`, `inspect_tree()`, `capability()`, `probe_roundtrip()` | Follow archive verification and staged activation. Understand the capability cache and how an offscreen STEP export, tessellation, and independent reopen verify the runtime. |
| [build_linux_release.py](../../backend/tools/build_linux_release.py), [panel-backend.spec](../../backend/panel-backend.spec), [tauri.conf.json](../../frontend/src-tauri/tauri.conf.json) | Release build entry point, spec, and `externalBin` | Inspect what PyInstaller includes, where the release tool stages the ELF binary, and how it verifies the sidecar inside the AppImage. |

For lifecycle failures, find the host service, API readiness, and owned desktop supervisor in that order. Note that the database service, development HTTP API, and frontend Vite server each have a separate endpoint and responsibility. [Run and review](../RUN_AND_REVIEW.md) · [Part 2C process evidence](../verification/p5-t11-part2c-lifecycle-report.md)

## Test the layer you are studying

| What to learn | Tests to read |
| --- | --- |
| Snapshot integrity and API behavior | [Document contract](../../backend/tests/test_document_contract.py), [operation transport](../../backend/tests/test_operation_transport.py), [operation persistence](../../backend/tests/test_operation_persistence.py) |
| Recompute, jobs, and stale drafts | [Recompute jobs](../../backend/tests/test_recompute_jobs.py), [job recovery](../../backend/tests/test_job_recovery.py), [browser job flow](../../frontend/e2e/jobs.spec.ts) |
| Cabinet, routing, and native acceptance | [Panel assembly](../../backend/tests/test_panel_assembly.py), [3D viewer](../../frontend/src/components/threeD/Panel3DViewer.test.tsx), [native reference comparisons](../../backend/tests/test_phase5_cad_acceptance.py) |
| Packaged startup and runtime | [Desktop setup](../../backend/tests/test_desktop_setup.py), [desktop lifecycle](../../backend/tests/test_desktop_lifecycle.py), [FreeCAD provisioning](../../backend/tests/test_native_runtime_provisioning.py) |

With the backend virtual environment and requirements in place, run this from the repository root:

```bash
cd backend
.venv/bin/python -m pytest tests/test_document_contract.py
```

`cd` selects the backend root. The second command uses that backend's installed interpreter and runs one contract test file. Its cases show valid saved documents and specific reasons malformed or inconsistent models are rejected.

From the repository root in a second terminal:

```bash
cd frontend
npm test
```

These commands select the frontend root and run the configured Vitest suite. For real browser flows, follow the [isolated browser setup](../../frontend/e2e/README.md). For optional database and packaged checks, use fixtures and dedicated test resources as described in [database operations](../database/OPERATIONS.md) and the release reports. Read those tests for their setup and success conditions before repeating them.
