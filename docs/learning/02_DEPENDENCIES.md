# 2 · Dependencies and why they are used

[Learning index](README.md) · [Architecture](01_ARCHITECTURE.md) · [Repository map](03_REPOSITORY_MAP.md)

## Development and runtime environments

| Situation | What you need | Where the versions come from |
| --- | --- | --- |
| Read the source | A text editor and Git. | [Repository guidance](../../AGENTS.md) |
| Develop the browser and API | Python with a project virtual environment, Node.js/npm, a modern browser with WebGL for 3D, and a PostgreSQL server with a project database. | CI pins Python 3.14.8, Node 24.18.0, npm 12.2.2, and uses PostgreSQL 18 for integration. These are reference versions for reproducing the checkout's development environment. [CI workflow](../../.github/workflows/ci.yml) · [Run guide](../RUN_AND_REVIEW.md) |
| Build the Linux desktop pilot | The browser and backend toolchains plus Rust/Cargo, Tauri build tools, Linux desktop libraries, and the PyInstaller release toolchain. The active release builder targets Arch Linux x86_64. | [Rust manifest](../../frontend/src-tauri/Cargo.toml) · [Release builder](../../backend/tools/build_linux_release.py) |
| Run the packaged desktop pilot | AppImage support or the documented extraction workflow, a supported Linux webview/graphics stack, a running PostgreSQL service and configured desktop profile, and writable application data storage. The application package includes the frozen Python backend. | [Part 2A release and database setup](../verification/p5-t11-part2a-release.md) · [Run guide](../RUN_AND_REVIEW.md#2-open-and-use-the-desktop-application) |
| Export and independently reopen native STEP | The pinned Linux x86_64 FreeCAD 1.0.2 runtime, with OCCT 7.8.1 and its bundled Python 3.11, verified through the application's runtime checks. | [Native CAD installation](../verification/p5-t11-part2b-native-install.md) |
| Run browser integration tests | A Playwright Chromium installation, the backend venv, and a PostgreSQL account that can create and drop the harness's own disposable database. | [Browser harness prerequisites](../../frontend/e2e/README.md) |

For exact builds, use [the backend requirements](../../backend/requirements.txt), [desktop requirements](../../backend/requirements-desktop.txt), [package-lock.json](../../frontend/package-lock.json), and [Cargo.lock](../../frontend/src-tauri/Cargo.lock). The Python requirements use equality pins. Many frontend manifest entries use compatible version ranges, with exact resolutions in the lockfile. `npm ci` installs from the lockfile. The versions below describe this checkout.

## Backend libraries

| Direct dependency | Version | Why this application uses it |
| --- | --- | --- |
| FastAPI | `0.143.2` | Maps HTTP endpoints to typed handlers, wires their dependencies, and exposes an OpenAPI description. Start with [app/main.py](../../backend/app/main.py). |
| Uvicorn | `0.54.0` | Runs the ASGI app in development and serves the inherited listener in the packaged sidecar. It owns the network serving lifecycle while FastAPI owns the routes. [Sidecar entry point](../../backend/desktop_main.py) |
| Pydantic | `2.14.1` | Validates shapes, enum values, IDs, cross-field rules, and snapshot relationships at runtime. It provides a common serialization boundary for HTTP, stored models, and worker inputs. [Working document model](../../backend/app/models/document.py) · [PDM](../../backend/app/models/pdm.py) |
| NetworkX | `3.7` | Represents relationships among electrical objects using graph structures. The application projects those relationships into its own nets and typed connections. [Graph engine](../../backend/app/services/graph_engine.py) · [Netlist engine](../../backend/app/services/netlist_engine.py) |
| OR-Tools | `9.15.6755` | Provides CP-SAT, which the placement solver uses to find feasible positions for devices with constraints and optimization objectives. The surrounding Python code supplies the enclosure, catalog sizes, and placement rules. [Placement optimizer](../../backend/app/algorithms/cp_sat_placement.py) |
| Shapely | `2.2.0` | Gives the backend planar geometry operations for overlaps, clearances, unions, and path/shape intersections. These complement the placement solver and the application's 3D geometry calculations. [Physical validation](../../backend/app/services/validation_engine.py) · [Schematic geometry](../../backend/app/services/schematic_engine.py) |
| SQLAlchemy | `2.0.55` | Supplies engine and pool management, transaction scopes, table types, and SQL expressions used by the repositories. The table definitions use PostgreSQL types and constraints where appropriate. [Database adapter](../../backend/app/persistence/database.py) · [Mappings](../../backend/app/persistence/models.py) |
| psycopg with `binary` extra | `3.3.6` | Implements the PostgreSQL driver under SQLAlchemy. The configured URL selects the psycopg dialect, and the frozen sidecar self-test checks the packaged binary implementation. [Database configuration](../../backend/app/persistence/config.py) · [Sidecar self-test](../../backend/desktop_main.py) |
| Alembic | `1.20.1` | Applies ordered schema changes and reports which revision a database has reached. Desktop setup uses the same migration history as development. [Migrations](../../backend/migrations/) · [Database management](../../backend/app/persistence/manage.py) |
| pytest | `9.1.1` | Runs unit and optional integration tests with fixtures and parametrized cases. It appears in the shared backend requirements because the development environment also runs tests. [Test setup](../../backend/tests/conftest.py) |
| HTTPX | `0.28.1` | Supports HTTP test clients, including tests that send actual requests to a packaged sidecar. [Desktop lifecycle tests](../../backend/tests/test_desktop_lifecycle.py) |

**PostgreSQL** is the external backing service. Its transactional writes, constraints, versioned storage, database clock, and row-locking mechanisms support the repository and job ownership model. **The Python standard library** also does substantial work. `hashlib` and `json` support content identity and exchange. `pathlib`, `os`, and `tempfile` manage paths and temporary files. `multiprocessing`, `threading`, `subprocess`, and Linux-specific process APIs support isolated computation. Export modules implement the project's CSV, SVG, PDF, FreeCAD script, and GLB serialization paths. [Jobs](../../backend/app/persistence/jobs.py) · [Asset store and GLB](../../backend/app/persistence/assets.py) · [Document exporters](../../backend/app/documents/)

## Frontend libraries and tools

| Dependency | Manifest version or family | Why this application uses it |
| --- | --- | --- |
| React and React DOM | `^18.3.1` | Compose the UI from typed components and mount it into the browser or desktop DOM. [Frontend entry point](../../frontend/src/main.tsx) |
| TypeScript and `@types/*` | TypeScript `^5.4.5` | Describe API and model shapes and check component calls before production compilation. The declaration packages supply types for Node.js, React, React DOM, and Three.js. Backend validation still happens at runtime. [TypeScript settings](../../frontend/tsconfig.json) · [API and model types](../../frontend/src/types/) |
| Zustand | `^4.5.2` | Coordinates shared project, job, operation, selection, and view state across pages and rendering surfaces. Use the stores to see which updates are shared and which are persisted to browser storage. [Stores](../../frontend/src/stores/) |
| Three.js | `^0.164.1` | Represents 3D scene objects, materials, transforms, tube geometries for route previews, and camera math. [Assembly primitives](../../frontend/src/components/threeD/PanelAssembly.tsx) |
| React Three Fiber | `^8.16.2` | Mounts a Three.js scene through a React `Canvas` and updates it from component state. [3D viewer](../../frontend/src/components/threeD/Panel3DViewer.tsx) |
| Drei | `^9.105.0` | Provides practical helpers such as orbit controls, transform gizmos, labels, and GLTF loading. [3D viewer](../../frontend/src/components/threeD/Panel3DViewer.tsx) · [Managed model loading](../../frontend/src/components/threeD/AssetObject.tsx) |
| `troika-three-text` | `0.52.5` | Supports text in the 3D scene. The viewer configures its font through the text builder. [Viewer text](../../frontend/src/components/threeD/viewerText.ts) |
| React Flow via `@xyflow/react` | `^12.12.0` | Renders interactive schematic nodes and edges, including symbol manipulation and connection gestures. Electrical rules remain in the backend. [Schematic viewer](../../frontend/src/components/schematic/SchematicViewer.tsx) |
| Lucide React and `clsx` | `^0.378.0` and `^2.1.1` | Lucide supplies common icons. The manifest includes `clsx` as a conditional class-name utility. The workspace also computes classes with template strings. [Workspace toolbar](../../frontend/src/components/workspace/WorkspaceToolbar.tsx) · [Manifest](../../frontend/package.json) |
| Tailwind CSS, PostCSS and Autoprefixer | Tailwind 3, PostCSS 8, Autoprefixer 10 | Compile utility styles and apply CSS processing. Feature-specific CSS controls the workspace, loading screen, and questionnaire where needed. [CSS processing](../../frontend/postcss.config.js) · [Workspace CSS](../../frontend/src/components/workspace/workspace.css) |
| Vite and the React plugin | Vite `^5.2.11`, plugin `^4.2.1` | Serve the frontend in development, support live updates, and build the static product bundle. Vite also defines a development proxy to FastAPI. [Vite configuration](../../frontend/vite.config.ts) |
| Vitest and jsdom | `^1.6.1` and `^24.1.3` | Run browser-like component and store tests in a lightweight DOM environment. [Frontend scripts](../../frontend/package.json) · [Viewer tests](../../frontend/src/components/threeD/Panel3DViewer.test.tsx) |
| Playwright test runner | `1.65.1` | Exercises real Chromium, FastAPI, and disposable PostgreSQL together, including interaction with an actual WebGL canvas. [Playwright config](../../frontend/playwright.config.ts) · [Browser test boundaries](../../frontend/e2e/README.md) |

## Desktop and native CAD

| Dependency | Why it exists |
| --- | --- |
| Tauri 2, `@tauri-apps/api`, and `@tauri-apps/cli` | Tauri hosts the frontend in a native WebView. The JS API invokes the trusted Rust commands. The CLI runs `tauri dev` and builds the distribution package. `tauri-build` processes build-time application metadata and permissions. [Desktop commands](../../frontend/src-tauri/src/lib.rs) · [Tauri configuration](../../frontend/src-tauri/tauri.conf.json) |
| Tauri shell and log plugins | The manifests list shell integrations and the Rust app registers the shell plugin. The current Linux desktop launch path uses its Rust supervisor for sidecar ownership. The Cargo manifest also declares the logging plugin. [Rust manifest](../../frontend/src-tauri/Cargo.toml) · [Supervisor](../../frontend/src-tauri/src/desktop.rs) |
| Rust `getrandom`, `serde`, `serde_json`, `log`, and Linux `libc` | The Rust manifest supplies OS randomness, serialization, logging infrastructure, and Linux system bindings. Inspect `getrandom` in the launch credential function and `libc` in locking, listener inheritance, and process supervision. [Rust entry points](../../frontend/src-tauri/src/lib.rs) · [Linux supervisor](../../frontend/src-tauri/src/desktop.rs) |
| PyInstaller and hooks-contrib | Freeze the Python sidecar and help collect Python modules, native extensions, and their supporting libraries. The repo spec adds its migrations, seeds, and native runtime manifest. [Desktop requirements](../../backend/requirements-desktop.txt) · [Sidecar spec](../../backend/panel-backend.spec) |
| WebKitGTK on the Linux pilot | Provides the system WebView and browser rendering environment for the bundled React app. The GPU/driver stack affects WebGL behavior. A browser test and a packaged WebKit test exercise different environments. [Linux desktop evidence](../verification/p5-t11-part2c-lifecycle-report.md) |
| FreeCAD, OCCT, and the bundled Python | Native workers use FreeCAD's Python modules and the OCCT geometry kernel to build shapes, export and reopen STEP, and tessellate geometry. The install archive, version, manifest, and offscreen probe protect compatibility. Interactive draft geometry can be shown in Three.js from the saved PDM. [Native worker entry](../../backend/app/geometry/native_entry.py) · [Native runtime report](../verification/p5-t11-part2b-native-report.md) |
| `jsonschema` `4.26.0` and Codex CLI | The separate developer orchestrator validates lifecycle instructions against a JSON schema and can launch Codex interactively for approved engineering tasks. It has its own environment and requirements. [Orchestrator README](../../orchestrator/README.md) |
