# PanelFlow study 2 · Desktop setup and application architecture

**Study date** 5 December 2026

**Baseline** P5-T11 Part 2C working tree, with Git HEAD `d9ba557db9327f2872024ca785281e652776e6ca` and the current Part 2A–2C changes.

## Recommendation

Keep the existing engineering pipeline, saved revision format, PostgreSQL schema and managed asset store. Give ordinary desktop users a private PostgreSQL runtime provisioned and supervised by PanelFlow, with first-launch setup inside the application. Retain the existing external PostgreSQL profile for teams with a database administrator. Keep native FreeCAD an optional, separately provisioned component. A user should be able to install, create and reopen a standard Distribution Board project from the GUI without a terminal or database credentials.

## Current setup and target user experience

The Arch pilot already bundles its backend, migrations and catalog seeds. A reviewer still prepares a PostgreSQL service, database and two logins, enters credentials through the packaged `db setup` CLI, and may use the documented AppImage extraction workaround. Native STEP has its own `cad install` and `cad verify` commands. The launcher owns a profile lock and loopback listener and checks backend identity before the renderer allows API operations. The desktop already has projects, draft recovery, revision history and saved artifacts. [Current run and review guide](../RUN_AND_REVIEW.md) · [Part 2C evidence](../verification/p5-t11-part2c-lifecycle-report.md)

| User task | Proposed experience |
| --- | --- |
| Install and first launch | Download the correct desktop package, install or open it, and see setup progress for the local storage, database and catalog. Launch the dashboard only after verification. An interrupted setup offers Retry or diagnostics while retaining existing data. |
| Create, edit and save | Offer New and Open from the project dashboard. Make draft save, recoverable edits and the published revision visibly distinct. Show the project storage location and allow sample projects only through an explicit choice. |
| Recompute and export | Guide the user through Save draft → Recompute → Review and apply → Validate and publish → Export. Show which step is blocked, why, and how to proceed. Show native STEP availability before submission and continue to expose saved STEP downloads. |
| Move, back up or restore work | Use the project package for sharing individual projects. Provide a separate backup and restore workflow for the complete profile. By default, uninstall removes the application binaries and retains user data. |

The publish workflow also needs a review of the existing capability. The editor offers a legacy generate-and-publish path and gates publication for edited working documents. The backend has a guarded publish endpoint that requires a matching report and current, eligible engineering data. Prototype the UI against that contract and keep blocked cases editable and recoverable. Where prototype engineering obligations prevent release, surface the specific reason. Changes to engineering qualification or certification are outside this study. PanelFlow implements prototype Distribution Board design. [Editor publication gate](../../frontend/src/stores/documentStore.ts) · [Publish endpoint](../../backend/app/api/routes_design.py) · [Publish validation](../../backend/app/services/publish_service.py)

## Architecture options

| Option | User experience | Engineering trade-off |
| --- | --- | --- |
| External PostgreSQL with setup wizard | GUI assists with connection tests, schema setup and troubleshooting. Someone still has to provision and maintain PostgreSQL. | Lowest implementation effort. Useful for advanced users and as an interim pilot. Retains the current deployment prerequisite. |
| **PanelFlow-managed private PostgreSQL** | A normal account launches PanelFlow and setup supplies the database, creates the catalog and stores private credentials. An offline package can include the required runtime. | Preserves current data and job behavior. Adds a per-platform runtime supply chain and responsibility for patching, supervision, backup, recovery and upgrades. Recommended for ordinary desktop installs. |
| Embedded SQLite rebuild | Local storage opens as a file and removes a separate database process. | Requires a new persistence and recovery design, a migration path and broad equivalence testing. SQLite WAL supports concurrent readers but only one writer at a time. The current schema and services use PostgreSQL types, migrations, setup locks and transactional `SKIP LOCKED` job claims. [Job persistence](../../backend/app/persistence/jobs.py) · [Setup locking](../../backend/app/persistence/desktop_setup.py) · [SQLite WAL](https://www.sqlite.org/wal.html) |

## Proposed architecture and data lifecycle

**Startup and ownership.** Extend the desktop supervisor and reuse the existing packaged database setup and verification logic. Acquire the profile lock, verify the selected runtime, start the profile-owned PostgreSQL server, apply pending migrations and catalog changes, then start the authenticated sidecar and enable the GUI. Show bounded progress and an actionable error when a stage fails. Make each stage repeatable and persist readiness only after schema, catalog, roles and asset-root checks pass. On exit, stop and observe the backend and its workers while the database remains available, then stop the owned database process. Keep operator-managed servers outside this application-owned shutdown path. [Current desktop supervisor](../../frontend/src-tauri/src/desktop.rs) · [Current database setup](../../backend/app/persistence/desktop_setup.py)

```mermaid
flowchart LR
    A[Launch desktop] --> B[Lock profile and verify runtime]
    B --> C[Start private PostgreSQL]
    C --> D[Verify schema catalog roles and assets]
    D --> E[Start owned backend]
    E --> F[Enable project dashboard]
    C -->|Setup cannot proceed| G[Show repair or retry]
    D -->|Verification fails| G
```

**Runtime and credentials.** Pin a supported PostgreSQL 18 minor release and platform binary set in a versioned, signed distribution manifest. Verify signatures or pinned hashes before executing downloaded components. Include a verified offline companion option and validate the exact binary provenance, dependencies, notices and redistributable terms in the feasibility phase. The official PostgreSQL Windows download page links a binary archive intended for embedding. On Linux, test a pinned build with the agreed glibc floor and any required shared dependencies. Initialize the cluster in per-user storage and bind it privately, using a private Unix socket where practical on Linux and exclusive loopback with SCRAM on Windows. Verify cluster and profile identity. Generate credentials locally, use an elevated identity only for setup and migrations, and use a restricted login for the sidecar. Validate operating-system credential storage or a protected per-user file with platform permissions. Keep connection secrets out of frontend state, command-line arguments and diagnostic bundles. [PostgreSQL Windows downloads](https://www.postgresql.org/download/windows/) · [PostgreSQL license](https://www.postgresql.org/about/licence/) · [Current profile and asset binding](../../backend/app/persistence/desktop_profile.py)

**Profiles, backups and sharing.** Record profile ID, mode, schema and runtime versions, database identity and asset root. Give an existing external profile an explicit path into the upgraded app and require a verified copy or restore before adopting it into managed storage. Quiesce writers for a full profile backup, capture the logical database dump plus all referenced content-addressed assets and a versioned checksum manifest, and test that backup with an isolated restore. Recreate credentials and roles securely. Verify schema, project opening and artifact hashes before making a restored profile active. The database file or dump alone cannot restore artifact data. Project sharing uses the supported project package and should check required catalog versions and report missing content on import. [Asset persistence](../../backend/app/persistence/assets.py) · [Project lifecycle documentation](../PROJECT_LIFECYCLE.md) · [PostgreSQL `pg_dump`](https://www.postgresql.org/docs/18/app-pgdump.html)

**Updates, repair and diagnostics.** Use signed packages and keep binaries, databases, assets, logs and extraction scratch separate. Before upgrading, verify disk space, runtime and schema compatibility, back up the affected profile, then apply supported migrations with progress and recovery instructions. Block unknown newer schemas safely. Treat PostgreSQL minor patching separately from major data upgrades, which need a tested dump/restore or `pg_upgrade` path. Keep a recovery copy until verification succeeds. Installer rollback by itself cannot reverse a committed schema migration. Add a diagnostic view with release identity, setup stage, last actionable error and a scrubbed export. If an updater is later chosen, use signed update metadata and include upgrade and interrupted-update acceptance. [PostgreSQL upgrades](https://www.postgresql.org/docs/18/upgrading.html) · [Tauri signed updater](https://v2.tauri.app/plugin/updater/)

**Optional native CAD.** Offer an in-app installation and verification entry point that calls the existing runtime-management logic, shows size and disk needs, and accepts a verified offline archive. Keep the current Linux FreeCAD 1.0.2 pin and qualify platform-specific variants separately. The Linux archive is about 759 MiB, with about 3 GiB extracted and around 5 GiB recommended for first installation on one filesystem. Verify and probe a staged copy before activation, retain the working generation during replacement and report failures without interrupting unrelated tools. Review redistributable terms and notices if PanelFlow mirrors or ships any upstream runtime. [Native CAD install evidence](../verification/p5-t11-part2b-native-install.md) · [Upstream assets](https://github.com/FreeCAD/FreeCAD/releases/expanded_assets/1.0.2)

## Acceptance and rollout

1. **Prove the managed runtime on one clean machine per platform.** With a standard account, install or unpack the runtime, initialize a private cluster, apply the packaged migrations and catalog and verify runtime grants. Start, stop and crash the packaged supervisor. Confirm ownership of every child and absence of any effect on an unrelated database installation. Establish the distribution footprint and the permitted binary sources before committing to this option.
2. **Pilot the first-run and repair flow.** Test fresh, offline, interrupted and retried setup, port occupation, no disk space, unreadable assets, damaged runtime and unsupported schema. Verify that retries preserve data, logs remain scrubbed and the dashboard opens only after setup is ready. Ask three to five reviewers, including Windows and Linux users, to install, create, save and reopen a project without staff assistance. Record steps, time, the failures they could recover from and any terminal use.
3. **Prove project, artifact and data safety.** Run the reference project through save, recompute, review, drawing/GLB export and reopen. Exercise API concurrency and stale publish evidence. For eligible native cases run installation, export and independent reopen on each qualified platform. Simulate crashes during recompute, artifact publication and database shutdown, and check status, previous hashes and lease fencing after restart. Exercise a full profile backup and isolated restore, then an actual predecessor-to-current upgrade with populated data. Compare projects, revisions and artifact hashes. Verify ordinary uninstall and reinstall retain the profile. [Current reference and lifecycle cases](../verification/p5-t11-part2c-lifecycle-report.md)

Qualify the ordinary desktop workflow when a standard user on a clean supported machine reaches the dashboard and reopens a saved project without a terminal, system PostgreSQL service or supplied database credentials. Track native CAD and offline installation as separate acceptance cases. This study used source and release-evidence review. Managed runtime prototypes, usability sessions, independent physical acceptance and genuine upgrade testing are proposed work.

## Effort estimate

These ranges are additional to the core Linux and Windows compatibility work. They assume one engineer familiar with the repo, an existing Tauri UI, packaged setup logic and access to clean Linux and Windows test machines.

| PanelFlow-managed PostgreSQL and desktop workflow | Engineer-days |
| --- | ---: |
| Runtime source, redistribution review and feasibility experiments | 4–6 |
| Runtime packaging, managed database bootstrap, supervision and fault handling | 10–16 |
| First-launch, retry, offline setup and diagnostic UI | 6–10 |
| Profile storage, external-profile transition, backup and restore | 7–11 |
| Upgrade preflight, repair, data-safe uninstall and release qualification | 7–12 |
| Project workflow polish, supported publish integration and usability checks | 7–11 |
| **Additional effort for core desktop setup and workflow** | **41–66** |
| Optional in-app native CAD install and verify after platform runtime qualification | 8–14 |

A wizard for operator-managed PostgreSQL is an interim option estimated at **10–16 engineer-days**. That work overlaps with the managed onboarding and repair line. A switch to SQLite is an alternative storage project estimated at **60–105 engineer-days** for schema and query redesign, database conversion and equivalence testing. It still needs a desktop installer, onboarding, updates and project workflow work. Hosted collaboration, certification and major engineering feature development are outside the estimates.

Combined with the compatibility study, budget **82–132 engineer-days** for easy core installation on the named Linux and Windows targets, or **99–162 engineer-days** including native STEP parity and the in-app native runtime installer. The ranges represent engineering time. Access to review machines, signing credentials and runtime redistribution decisions can extend the schedule. Re-estimate after the first managed-runtime prototypes and the editor publish feasibility test. [Linux and Windows compatibility study](LINUX_WINDOWS_COMPATIBILITY.md)
