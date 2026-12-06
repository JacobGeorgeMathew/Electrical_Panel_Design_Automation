# 3 · Repository, folders and subfolders

[Learning index](README.md) · [Architecture](01_ARCHITECTURE.md) · [Code tours](04_CODE_TOURS.md)

Paths in the tables are relative to the repository root unless a section gives a shorter prefix. Start with source folders. Local environments, caches, compiled products, and retained test output can add many folders to the same checkout.

## Repository root

| Path | What it contains |
| --- | --- |
| `backend/` | Python application, migrations, test fixtures, tools, and sidecar packaging. |
| `frontend/` | React workspace, CSS, TypeScript contracts, browser tests, and the active Tauri desktop project. |
| `docs/` | Development instructions, engineering contracts, design decisions, studies, and verification records. |
| `orchestrator/` | A developer tool that schedules work against a lifecycle plan and manages interactive Codex task attempts. |
| `planning/` | The structured development lifecycle, schema, historical plan revisions, and local attempt records. |
| `.github/` | Continuous-integration workflows and result summarization. |
| `src-tauri/binaries/` | A root-level binaries directory in this checkout. The release tooling stages the active sidecar under `frontend/src-tauri/binaries/`. |
| `prompts/` and `reports/` | Checkout directories for development materials. The inspected tree has `prompts/phase1/` and `prompts/phase2/`, while current structured task definitions live under `planning/`. |
| `orchas/` | Local Python virtual environment layout with `bin/`, `include/`, `lib/`, and `pyvenv.cfg`. |
| `.git/`, `.agents/`, `.codex/`, `.aws/` | Git metadata and local tool/configuration directories. Application setup uses its own documented environment and profile. |
| `README.md`, `AGENTS.md`, `.gitignore` | Overview, repository working conventions, and ignore rules. Compare older overview commands with the current run guide. |
| Root assessment, summary, and diagram files | `ARCHITECTURE_ASSESSMENT.md`, `CODEX_IMPLEMENTATION_ESTIMATE.md`, `DB_WORKFLOW.md`, `Directory_Structure.txt`, `Information.txt`, `LAYOUT_PIPELINE_INTEGRATION_SUMMARY.md`, `PROJECT_STATUS_REPORT.md`, and `Architecture_1.png` describe development context. Check their claims against current source before using them as instructions. |

## Backend

### Application package

| Folder under `backend/app/` | What belongs here |
| --- | --- |
| Package root | `main.py` creates the FastAPI app and manages its lifespan, middleware, and routes. `observability.py` provides structured local diagnostics and safe logging. |
| `api/` | HTTP routers. Read `routes_projects.py`, `routes_documents.py`, `routes_design.py`, `routes_operations.py`, and `routes_jobs.py` for editor flow. Catalog, requirements, schematic, layout, validation, CAD, and asset requests have related modules. `dependencies.py` binds requests to database-backed services. |
| `models/` | Pydantic API and domain types. `cem.py`, `pdm.py`, `document.py`, and `document_api.py` define the central design and save contracts. Other modules describe electrical topology/graphs, loads, schematic, operations, validation, catalog evidence, and CAD input. |
| `services/` | Coordinates project actions, loads catalog data, validates requirements, calculates engineering values, constructs electrical outputs, plans physical layouts, and exposes CAD and lifecycle functions. `orchestrator.py` in this folder is the in-app design pipeline, distinct from the root developer tool. |
| `services/stages/` | Stage dependency contracts, incremental scheduling, cache bindings, and electrical, physical, BOM, and CAD stage adapters. The directory also contains package initialization. |
| `services/operations/` | Operation registry and handlers for engineering edits, components, infrastructure, placement, optimization, and schematic changes, plus history projection. |
| `engineering/` | Lower-level electrical rules, load methods, selection, thermal screening, functional checks, and evidence contracts. The services decide when and with what inputs to invoke them. |
| `algorithms/` | CP-SAT placement, locked placement, layout configuration, duct routing, path search, routing constraints, and schematic routing. These modules expose calculations and constraints separately from HTTP and project persistence. |
| `geometry/` | Primitive/native kernel boundaries, CAD feature assembly, coordinate transforms, STEP import/export, tessellation, native worker launch, capability checks, runtime provisioning, and runtime permission helpers. The gzip manifest pins the supported extracted FreeCAD tree. |
| `documents/` | Revision-based BOM/wire schedules, drawing layout, SVG/PDF serialization, and drawing font support. The directory name refers to exported documents. Working design documents are handled by `models/document.py` and the document service/repository. |
| `jobs/` | Durable queue execution through `runner.py` and bounded worker subprocesses through `worker.py`. Durable job records and leases are implemented under `persistence/`. |
| `persistence/` | Database connection and configuration, generated table definitions, repositories for projects, catalogs, documents, revisions, operation batches and jobs, plus imports, audits, asset files, and desktop setup/profile/roles. |
| `repositories/` | Legacy in-memory/JSON-style repository adapters used by explicit paths and fixtures. Database-backed HTTP services use the repositories under `persistence/`. |
| `data/` | JSON data for templates, example projects, catalog components, enclosures, panel hardware and engineering rules. Import tools and tests consume these files. PostgreSQL supplies the active catalog in the running application. |
| `security/` | Local session and boundary checks that protect API requests from unexpected browser origins and protect mutating calls. |

### Packaging, schema, and tests

| Path under `backend/` | What belongs here |
| --- | --- |
| `requirements.txt`, `requirements-desktop.txt`, `.env.example` | Python dependency pins, additional freeze tools, and example environment configuration. Set the backend's environment in its launching process. |
| `desktop_main.py`, `panel-backend.spec` | Packaged backend entry point and PyInstaller collection instructions. |
| `alembic.ini`, `migrations/env.py` | Alembic settings and migration runner integration. `migrations/script.py.mako` is the revision template. |
| `migrations/versions/` | Ordered migrations from frozen baseline through application, constraints, projects, design documents, operations, stage results, jobs, engineering catalog, and desktop profile binding. SQL and JSON migration resources also live here. |
| `tools/` | Development database initialization, disposable PostgreSQL CI execution, generated schema mappings, wire export examples, FreeCAD manifest generation, and Linux release assembly. |
| `tests/` | pytest unit, integrity, and integration suites. `conftest.py` supplies isolated PostgreSQL fixtures when explicitly enabled. Tests usually live by subject in this folder. |
| `tests/fixtures/cad_reference/` | Native CAD fixtures, probe helpers, expected geometry and observed reference data. |
| `tests/fixtures/catalog_reviewed/` | Reviewed catalog import test payloads and source evidence. |
| `tests/fixtures/design_baselines/` | Expected designs, cases, and version pins. `db-pipeline-5/` contains its pinned observations. `source-revisions/` records source identities for historical evidence. |
| `tests/fixtures/engineering_reference/` | Worked engineering examples, published cases, and source references. |
| `tests/fixtures/geometry_transforms/` | Shared orientation and coordinate transform examples. |
| `tests/fixtures/native_step_completion/` | Native STEP completion fixtures, including rejection cases for unsupported routes. |
| `.venv/`, `__pycache__/`, `.pytest_cache/`, `build/`, and `dist/` | The installed interpreter environment, caches, and local build outputs. Existing build areas may contain extracted bundles or disposable verification databases. |

## Frontend and desktop

| Path under `frontend/` | What belongs here |
| --- | --- |
| Package root | `index.html`, the package manifest and npm lockfile, Vite/TypeScript/CSS configs, dev environment defaults, and Playwright configs. |
| `src/` | `main.tsx` mounts the UI. `App.tsx` checks readiness. `MainApp.tsx` switches between dashboard and workspace. `index.css` holds global style setup. |
| `src/api/` | API base configuration, readiness, shared request client, token management, artifact request helpers, and test session utilities. |
| `src/assets/images/` | Frontend image assets such as the loading screen image. The parent `src/assets/` is for bundled frontend inputs. |
| `src/pages/` | Dashboard and main project workspace page. |
| `src/components/` | Feature-level UI components. The subfolders below follow the major visible parts of the application. |
| `src/hooks/` | Cross-cutting React hooks such as project recovery synchronization. |
| `src/stores/` | Zustand stores and adapters for projects, working documents, jobs, commands, recovery, selection, and workspace preferences. |
| `src/types/` | TypeScript representations of the API and engineering contracts. `src/types/fixtures/` holds sample contract JSON for tests. |
| `public/` | Files Vite serves as public static assets, including the font notice. |
| `e2e/` | Playwright specs, the isolated browser harness, and scripts that launch a test frontend, backend, and disposable PostgreSQL database. |
| `scripts/` | Development utilities for baseline measurements and GLB checks. |
| `node_modules/`, `dist/`, `test-results/`, `playwright-report/` | Installed dependencies, built frontend bundle, and browser-test artifacts/reports. |

| Folder under `frontend/src/components/` | What its UI does |
| --- | --- |
| `bom/` | Displays and navigates BOM information. |
| `catalog/` | Searches component catalogs, displays metadata and previews, and exposes supported insertion actions. |
| `common/` | Reusable viewport shell, wire inspector, loading mark, and legacy UI helpers. |
| `layout/` | Shows physical layout as a 2D view and maps pointer input into layout coordinates. |
| `loading/` | Displays startup/readiness progress, errors, and Retry. |
| `projects/` | Provides enclosure configuration and project/revision controls used in the workspace. |
| `requirements/` | Renders the questionnaire, load schedule, suggestions, input Save, and the current generation action. |
| `schematic/` | Converts saved schematic data into React Flow graphics and presents connection interaction/preview. |
| `threeD/` | Renders cabinet and component primitives, routes, managed CAD assets, and camera and geometry helpers. |
| `validation/` | Displays working validation evidence and physical issues. |
| `workspace/` | Surrounds the engineering views with menus, tools, hierarchy, inspector, commands, job review, dialogs, and CAD artifact controls. |

| Path under `frontend/src-tauri/` | What belongs here |
| --- | --- |
| `src/` | Rust entry point, trusted WebView commands and Linux sidecar supervisor. |
| `capabilities/` | Tauri capability configuration controlling which windows may invoke selected commands. |
| `permissions/` and `permissions/autogenerated/` | App command permission definitions and generated entries for trusted launch/session invocations. |
| `icons/` | Packaging icons for platform formats. The presence of an icon format alone says little about runtime qualification. |
| `binaries/` | Staged target-specific sidecar for Tauri's configured external binary. |
| `gen/schemas/` and `target/` | Generated Tauri schemas, Cargo outputs, and bundle artifacts. |
| `Cargo.toml`, `Cargo.lock`, `tauri.conf.json`, `build.rs` | Rust dependencies, resolved versions, Tauri build/bundle settings, and build-time integration. |

## Documentation and development tooling

| Path | What to read there |
| --- | --- |
| `docs/` | Task-specific guides for running, lifecycle, CAD workspace, panel assembly, wiring, drawings, generation, and engineering operations. |
| `docs/architecture/` | Cross-layer contracts, invariants, local trust, worker bounds, document operations, stage dependencies, and guarded publication. |
| `docs/database/` | Schema references, example SQL, operations procedures, versioning, migrations, catalog storage, and revision integrity. |
| `docs/decisions/` | Reviewed scope and electrical or engineering decisions. |
| `docs/engineering/` | Methods, load preview, versioned registry, and thermal screening explanations. |
| `docs/examples/wiring/` | Example schematic and wiring outputs. |
| `docs/learning/` | This study path, architecture, dependency guide, repository map, and source tours. |
| `docs/studies/` | Proposed Windows/Linux compatibility and easier desktop setup architecture, with estimates. |
| `docs/verification/` | Historical acceptance, performance, native CAD, and Part 2A–2C release/lifecycle reports. Read each as evidence for the snapshot and environment it specifies. |
| `.github/workflows/` and `.github/scripts/` | CI jobs and scripts that collect or test the result summaries. |
| `planning/`, `planning/lifecycle_history/`, and `planning/task_reports/` | The active development lifecycle JSON and its schema, historical lifecycle snapshots, and local per-task attempt reports and evidence. Local journal or execution state files may also be present. |
| `orchestrator/` and `orchestrator/config/` | CLI modules for configuration, lifecycle loading/validation, scheduling, evidence review, and progress state. Config holds model and execution settings. |
| `orchestrator/codex/`, `orchestrator/examples/`, `orchestrator/tests/` | Dispatcher interfaces and the interactive launch path, example prompts/reports/terminal output, and unit tests for the development tooling. |
| `orchestrator/bin/`, `include/`, `lib/` in the same local environment | Local Python environment files can coexist with the development orchestrator source in this checkout. |
