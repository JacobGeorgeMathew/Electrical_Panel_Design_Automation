# Learn PanelFlow from the source

PanelFlow is a prototype for designing **Distribution Board (DB)** electrical panels. It turns saved electrical requirements and catalog selections into a working design with a schematic, physical placement, wiring routes, a bill of materials, and a 3D assembly. Separate publication rules govern saved revisions and the CAD and documentation exports that use them. The workspace can display **Panel Studio** as its product label.

This guide describes the `phase_5` working tree based on `d9ba557`, including the Part 2A–2C desktop changes and the current **Generate panel design** and draft cabinet preview paths. Use the implementation and its tests to resolve differences with older design notes. [Current run guide](../RUN_AND_REVIEW.md) · [Approved product scope](../decisions/approved-product-scope.md)

## Reading order

| Read | What you will be able to explain |
| --- | --- |
| [1. Application architecture](01_ARCHITECTURE.md) | How the browser or desktop window, FastAPI, platform processes, database, and asset files work together. |
| [2. Dependencies and their purpose](02_DEPENDENCIES.md) | Which libraries handle validation, geometry, UI, storage, packaging, and testing, and when you need each one. |
| [3. Repository map](03_REPOSITORY_MAP.md) | Where to find the application, domain algorithms, fixtures, documentation, release tooling, and development orchestrator. |
| [4. Important files and functions](04_CODE_TOURS.md) | How to follow real calls from the UI to the API, use the tests as examples, and trace the resulting data to the screen. |

## What to learn first

You can follow the reading tours with a text editor and Git. For hands-on work, start with browser development. It uses the same React UI and engineering backend as the desktop pilot, with a shorter startup path.

| Topic | Learn enough to do this | Where it pays off |
| --- | --- | --- |
| Terminal and Git | Navigate with `pwd` and `cd`, interpret exit codes, work across two terminals, set a process environment variable, and read `git status` and `git diff`. | Backend and frontend startup, dependency setup, and distinguishing your edits from the existing working tree. |
| Python | Read modules, function annotations, classes, context managers, exceptions, virtual environments, and basic unit tests. | API handlers, service calls, worker entry points, and the boundary around a database transaction. [Python tutorial](https://docs.python.org/3/tutorial/) |
| HTTP and JSON | Recognize a request method, URL, status code, response body, header, and the same-origin model. Learn what GET, POST and PUT mean in the application's workflow. | Inspecting `/health` and `/ready` and tracing project creation, input Save, and the queued generation request in your browser's Network tab. |
| JavaScript, TypeScript, and React | Read types, interfaces, promises, JSX, props, state, and effects. Then learn how a Zustand selector connects a component to a store. | Understanding why the 3D view changes after a generation proposal is accepted. [TypeScript Handbook](https://www.typescriptlang.org/docs/handbook/intro.html) · [React Quick Start](https://react.dev/learn) |
| SQL and PostgreSQL | Read tables, primary and foreign keys, joins, roles, transactions, and schema migrations. Compare a record ID with a content hash. | Finding where project metadata, versioned catalogs, saved designs, and job state are stored. [PostgreSQL tutorial](https://www.postgresql.org/docs/18/tutorial.html) |
| Electrical panel vocabulary | Learn what incomer, feeder, protective device, terminal, conductor, net, neutral, protective earth, enclosure, DIN rail, and wiring duct mean. | Following the same electrical objects through requirements, schematic, layout, and exports. Treat the thresholds and catalog data here as prototype engineering assumptions. [DB methods](../engineering/db-methods.md) · [Electrical semantics decisions](../decisions/approved-electrical-semantics.md) |
| Geometry and optimization | Learn XYZ coordinates, local and assembly frames, bounding boxes, rotations, constraints, and shortest-path search. | Understanding why the mounting plate has offsets, why placement must satisfy clearances, and why wires must route through the duct network. [Oriented geometry](../ORIENTED_PHYSICAL_GEOMETRY.md) · [Panel assembly](../PANEL_ASSEMBLY.md) |
| Optional desktop and CAD topics | Learn Rust ownership at a reading level, process trees, file descriptors, native libraries, and the difference between a solid and its display mesh. | Studying Tauri, the packaged Python sidecar, or the separate native FreeCAD worker. [Packaged lifecycle evidence](../verification/p5-t11-part2c-lifecycle-report.md) |

## First walkthrough

1. **Read the code before configuring storage.** Open [the architecture diagram](01_ARCHITECTURE.md#system-boundaries), then find the startup components and APIs in [the first code tour](04_CODE_TOURS.md#startup-and-project-creation).
2. **Set up development mode.** Follow the two-terminal procedure in the run guide. Use a dedicated development database for experiments. If you are reopening an existing database, use its matching asset directory and begin with the read-only database status check. [Run and review guide](../RUN_AND_REVIEW.md#1-run-the-project-for-development)
3. **Create a sample project.** Choose Distribution Board, enter a name, and optionally enter an installation-site label in **Location**. That label is project metadata. The configured PostgreSQL database and asset root determine storage.
4. **Follow one generation request.** Open **Requirements**, save any changed inputs, and click **Generate panel design**. In **Activity & errors**, watch the job, review the proposal, and click **Apply recompute proposal**. Inspect **3D Assembly** and try **Close door** and **Open door**. Follow the schematic, placement, and wire to learn which information each view uses.
5. **Try an edit and reopen the project.** Notice when the UI reports unsaved inputs, a pending proposal, a saved working design, or a published revision. For an existing published example, inspect the revision and its artifact records separately from the working draft. [Project lifecycle](../PROJECT_LIFECYCLE.md)

### Read-only checks while learning

Run these in a terminal with the development backend running. A successful liveness check shows that FastAPI is serving requests. A successful readiness check also shows that the backend can use the configured database and its expected migration head.

```bash
curl -i http://127.0.0.1:8731/health
curl -i http://127.0.0.1:8731/ready
```

- The first command prints the HTTP status and health response. `-i` includes response headers.
- The second command prints readiness and its HTTP status. Expect `200` and `READY` when the development database is usable. A PostgreSQL connection can succeed while the schema is still unready.

Useful questions to answer as you read:

- Which command writes the requirements draft, and which command starts engineering work?
- Why can the same saved layout have a 3D cabinet preview without a published CAD revision?
- Which identifiers connect a schematic symbol and a 3D component? Which hash ties an artifact to its bytes?
- Where would you look if the backend is healthy but database readiness fails?

### Terms used in the guides

| Term | Meaning here |
| --- | --- |
| DB and PostgreSQL | **DB** in a panel type or code name means **Distribution Board**. PostgreSQL is the database service that stores the project. |
| CEM, PDM, BOM | The Canonical Engineering Model records electrical intent. The Physical Design Model records geometry and physical relationships. The bill of materials is a derived parts and quantities view. |
| Draft, proposal, revision | The draft is the working document. A proposal is a candidate change awaiting explicit acceptance. A published revision is a frozen output with its own validation and artifact records. |
| Sidecar and worker | The sidecar is the Python backend process shipped with the desktop app. Workers are child processes that run bounded computation or native CAD within the backend's execution model. |
| GLB and STEP | GLB packages a 3D scene for display. STEP is the exchange format used here for independently reopenable native CAD geometry. |
| Fixture and migration | A fixture is an explicit input or test setup. A migration is an ordered change to a database schema or its required data. |
| Pin and hash | A pin identifies an expected version or content identity. A hash is calculated from content and can be used to check that identity or detect changes. |
