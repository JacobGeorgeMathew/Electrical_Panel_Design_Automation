# 1 · Application architecture and data flow

[Learning index](README.md) · [Dependencies](02_DEPENDENCIES.md) · [Code tours](04_CODE_TOURS.md)

## System boundaries

PanelFlow is a **modular monolith**. One FastAPI application contains the HTTP routes, service logic, engineering stages, and persistence adapters. The React frontend runs in a browser during ordinary source development and in a Tauri WebView for desktop use. Worker processes execute bounded computation and optional native CAD tasks on the same machine.

```mermaid
flowchart LR
    U[User] --> UI[React workspace and dashboard]
    T[Tauri on desktop] -->|Hosts WebView| UI
    T -->|Supervises packaged process| API
    UI -->|Local REST JSON| API[FastAPI and Uvicorn]
    API --> S[Project and engineering services]
    S --> P[Persistence and repositories]
    P --> PG[(PostgreSQL)]
    P --> A[(Managed assets)]
    S --> J[Durable job runner]
    J --> P
    J --> W[Bounded worker processes]
    W -->|Native CAD capability| F[Separate FreeCAD runtime]
```

| Layer | Who owns the behavior |
| --- | --- |
| Presentation and interaction | React components render forms, the schematic, and CAD views. Zustand holds project data, job and proposal tracking, selection, tools, and display preferences. |
| API and validation at the boundary | FastAPI binds routes to services and translates structured errors into HTTP responses. Pydantic validates request and domain contracts. The local session boundary restricts browser origins and protects mutations with a local credential. |
| Domain and application logic | Services load versioned inputs, execute or schedule calculations, coordinate editing and storage, and produce projections. Engineering modules implement rules. Algorithms solve placement and routing problems. |
| Durable state and file storage | PostgreSQL stores records, snapshots, version pins, relationships, job state, and file metadata. Managed storage contains artifact bytes addressed and checked by their hashes. |
| OS integration | Tauri supplies the native window and Linux launch supervision. PyInstaller freezes the Python sidecar with its application resources. The operating system and operator supply PostgreSQL and the separate native CAD runtime for the pilot. |

Backend calls enter through route modules before reaching a domain service. The database passes through FastAPI dependencies. The code separates database reads from expensive calculation and uses short write transactions for changes and publication. [API composition](../../backend/app/main.py) · [Dependency wiring](../../backend/app/api/dependencies.py) · [Local application trust](../architecture/local-application-trust.md)

## The design models

| Model | What it represents | Example |
| --- | --- | --- |
| Requirements | User inputs and their validation state, including supply, incomer, feeder, enclosure, and optional load-schedule data. | A Distribution Board with a selected feeder count and enclosure IP requirement. |
| Canonical Engineering Model (CEM) | Electrical intent and identity. It carries calculation results, component references, modules, the electrical graph, nets, and connections. | An outgoing breaker with named terminals connected to a particular net. |
| Physical Design Model (PDM) | The selected enclosure, dimensions in millimetres, mounting plate offsets, devices, rails, ducts, cabinet accessories, routed wires, and physical validation information. | A placement refers to its CEM component and describes a lower-corner position and orientation in the enclosure frame. |
| Schematic presentation | Symbols, locations, and drawing presentation associated with the electrical model. | Moving a symbol on the screen changes its presentation and keeps its electrical identity. |
| Working document and snapshots | The editable aggregate around requirements, CEM, PDM, and schematic. It records stable references, versions and hashes, dirty stages, and generation intent. A newly created document can start with requirements only. | Applying a reviewed proposal advances the document and saves its model snapshots. |
| Published revision | A frozen set of compatible model snapshots, validation evidence, version pins, projections, and metadata for associated artifacts. | A saved revision can reopen or export its own files after the working document has advanced. |

Stable IDs let the schematic, 3D layout, BOM, and wires refer to the same design objects. Version pins identify engineering inputs such as catalog versions and generator versions. Hashes check snapshot and file content. Document sequences, project lock versions, and job lease tokens protect different kinds of concurrent changes. [Domain contracts](../architecture/current-contracts.md) · [Versioned document](../architecture/versioned-document-contract.md)

For example, a feeder breaker has a CEM component ID and terminal identities. A net groups electrically related terminals, and a typed connection describes a link between endpoints. The same component can have a schematic symbol, a PDM placement inside the enclosure, and a BOM row. A PDM wire route can trace back to its connection while carrying its own geometry and duct references. The data flows from electrical meaning to physical representation. [Connectivity invariants](../architecture/db-connectivity-invariants.md)

## From a project to a panel design

```mermaid
sequenceDiagram
    participant U as User and React stores
    participant API as FastAPI services
    participant DB as PostgreSQL
    participant W as Job runner and workers
    U->>API: Create project and save edited inputs
    API->>DB: Write project and working document
    U->>API: Generate panel design
    API->>DB: Enqueue recompute with saved base
    API-->>U: Return queued job
    W->>DB: Claim job and resolve pinned inputs
    W->>W: Execute and validate required stages
    W->>DB: Retain review proposal and job result
    U->>API: Poll job status
    API-->>U: Return proposal when completed
    U->>API: Apply reviewed proposal
    API->>DB: Verify base and save accepted snapshots
    U->>API: Request cabinet preview for saved PDM
    API-->>U: Return cabinet assembly geometry
```

1. **Create and edit.** The dashboard creates a named project and an initial working document. **Save draft** persists changes to inputs and configuration. Recovery can preserve unfinished edits independently. The form's **Location** is a searchable site label stored on the project.
2. **Submit generation.** The **Generate panel design** command uses the recompute job API, with a saved document ID, sequence, version, and a retry-safe request identity. The frontend can resume polling a retained job after reload.
3. **Compute the stage dependency graph.** Requirements feed calculations, component selection, connectivity, and schematic. Catalog enclosures feed zoning and constrained placement. The physical branch reserves and models ducts and cabinet hardware, routes wires, checks the result, and produces BOM and CAD projections. The scheduler executes the affected stages in dependency order and can reuse results whose exact inputs and versions match.
4. **Review and apply.** Generation produces a proposal. Explicit acceptance checks the original base, the current document, and protected manual or locked design intent before installing new snapshots. The saved draft can then display its 3D cabinet directly. The viewing endpoint projects geometry from the saved PDM, and the frontend uses that PDM's hash to prevent displaying parts from another draft or revision.
5. **Publish under a separate contract.** The protected Publish API requires current stage evidence, matching validation evidence, and required engineering checks that permit release. Draft generation is available in the current workspace. The old combined generation/publication endpoint rejects legacy publication requests. Use a known published example when studying saved CAD artifacts.

The placement solver optimizes feasible placements within declared limits. The routing path uses physical duct connectivity, candidate paths, and independent checks. A failed hard constraint can reject an enclosure candidate or the entire generation. Some engineering checks can remain unresolved even when a draft is viewable. [Stage dependencies](../architecture/stage-dependencies.md) · [Recompute jobs](../RECOMPUTE_JOBS.md) · [Protected publication](../architecture/protected-publication.md)

## Persistence and recovery

- **Project data and metadata.** Project rows carry the name, description, and location. Working documents reference separately stored snapshots. Published artifacts and revisions have their own durable records. Catalog versions are independently published and pinned by the designs that use them.
- **Editor state.** Local inputs and transient overlays can differ from persisted snapshots. Save inputs, accept a validated operation, or recover a checkpoint through its own entry point. Undo and redo of accepted engineering operations are versioned commands. Camera, selection, and visibility are presentation state.
- **Artifact bytes.** The asset store hashes files and records managed paths, digests, and sizes. The backend resolves a managed URL and checks integrity. A project package supports individual project import and export. A full profile backup requires both the database and the matching assets.
- **Concurrency and interruption.** PostgreSQL owns the durable queue. A worker claims a time-limited lease tied to its owner and token. A stale worker cannot publish a result once it loses its lease. Recovery can requeue supported safe work. Failure or cancellation retains previously valid snapshots and artifact references.
- **Schema and profiles.** Alembic supplies ordered migrations. The working tree includes head `0010_desktop_profile`. The desktop setup pairs a profile ID, database identity, and asset root and verifies schema, catalog, permissions, and a restricted runtime role.

In development, `DATABASE_URL` selects the application database and `PANEL_DATA_DIR` controls the root for `assets/`. The default development assets are under `~/.panelstudio/assets`. The Linux AppImage uses a profile under the XDG data location. By default its assets are under `~/.local/share/com.jacob.panelstudio/assets`. Keep the existing asset location paired with the selected database when reopening projects. [Run and review guide](../RUN_AND_REVIEW.md)

[Storage schema](../database/DESIGN_DOCUMENT_STORAGE.md) · [Operation persistence](../architecture/operation-batch-persistence.md) · [Revision integrity](../database/REVISION_INTEGRITY.md) · [Part 2A setup](../verification/p5-t11-part2a-release.md)

## Desktop startup and shutdown

| Mode | Who starts the backend | How the UI becomes ready |
| --- | --- | --- |
| Browser development | Start Uvicorn separately with the database configuration and development local mode. Run Vite in a second terminal, normally on port `3000`. | The loading page polls `/ready` on the configured API, normally `127.0.0.1:8731`. |
| Tauri source development | Start the development backend separately. Tauri starts the frontend development server and opens its debug window. | The debug window uses the development backend and its local-session flow. |
| Part 2C Linux AppImage | When the trusted window requests launch, the Rust code obtains a profile lock and loopback listener, supervises the sidecar, and passes the owned listener and launch identity. | The renderer verifies the expected launch proof on the readiness response before using the release backend. The sidecar checks the desktop database profile. |

On normal Linux desktop exit, the supervisor observes the owned backend, allows graceful queue drain after the stdin pipe closes, and applies bounded cleanup if needed. Worker sessions and native subprocesses belong to the owned process tree. Safe restart still depends on the database lease and publication fences. The loopback port and lock make ownership visible and prevent two release profiles from using the fixed listener together. The documented pilot target is Arch Linux x86_64. [Release lifecycle report](../verification/p5-t11-part2c-lifecycle-report.md)
