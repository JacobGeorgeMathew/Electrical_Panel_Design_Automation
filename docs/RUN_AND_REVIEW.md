# Run and review PanelFlow

This guide covers source development, running the packaged desktop application, and sending the Part 2C build to a reviewer. The desktop pilot targets **Arch Linux x86_64** and uses **PostgreSQL 18**. Use the packaged AppImage to review startup, shutdown, and persistence. Use development mode when you want to edit the source and see changes immediately.

## 1. Run the project for development

Use the repository, Python and Node.js with npm. The Part 2C release was built with Python 3.14 and Node.js 24, which are suitable starting points for this checkout. Use a dedicated **development** PostgreSQL database and a login that owns it. [Local PostgreSQL setup](#4-provision-an-isolated-local-postgresql-database)

### Terminal 1 · FastAPI backend

From the repository root, run the following. Enter your own development database URL at the hidden prompt. For the local example in section 4, the URL format is `postgresql+psycopg://panelflow_dev:<encoded-password>@127.0.0.1:55432/panelflow_dev`. Replace the placeholder with your password and percent-encode reserved URL characters in it.

```sh
cd backend
python -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
DATABASE_URL=$(.venv/bin/python -c 'from getpass import getpass; print(getpass("Development PostgreSQL URL: "))')
export DATABASE_URL
export PANEL_DATA_DIR="$HOME/.local/share/panelflow-dev"
```

| Command | What it does |
| --- | --- |
| `cd backend` | Enters the directory containing the FastAPI app and its migration tooling. |
| `python -m venv .venv` | Creates the backend's isolated Python environment. If a suitable `.venv` already exists, reuse it. |
| `.venv/bin/python -m pip install -r requirements.txt` | Installs the pinned backend dependencies into that environment. |
| `DATABASE_URL=$(...)` | Prompts for your PostgreSQL URL without echoing it or placing its value in shell history. |
| `export DATABASE_URL` | Passes that private connection setting to backend commands started from this terminal. |
| `export PANEL_DATA_DIR=...` | Places fresh development assets under a separate home directory. For an existing development database, use the data directory that already contains its matching assets. |

For a **new development database**, initialize it once before starting the backend.

```sh
.venv/bin/python -m app.persistence.manage initialize
.venv/bin/python -m app.persistence.manage import-legacy
.venv/bin/python -m app.persistence.manage seed-constraints
```

- `initialize` applies the checked-in Alembic migrations to the database named in `DATABASE_URL`.
- `import-legacy` loads the prototype catalog, hardware and bundled sample projects for development.
- `seed-constraints` applies the checkout's pinned engineering validation policy.

For an existing development database, start with the status command. Treat migration of a database with valuable data as a separate, backed-up operation.

```sh
.venv/bin/python -m app.persistence.manage status
PANEL_LOCAL_MODE=development .venv/bin/python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8731
```

- `status` shows the migration revision and whether the database is ready. Expect `Ready: True` before using the workspace.
- The `uvicorn` command starts FastAPI on loopback port `8731`. `PANEL_LOCAL_MODE=development` enables the local development frontend session, and `--reload` restarts the backend when Python source changes. Leave this terminal open. Press **Ctrl+C** in it to stop the development backend.

### Terminal 2 · React frontend

Open a second terminal at the repository root.

```sh
cd frontend
npm ci
npm run dev -- --host 127.0.0.1 --strictPort
```

- `cd frontend` enters the React and Vite project.
- `npm ci` installs the exact dependency versions recorded in `package-lock.json`.
- `npm run dev` starts Vite. `--` passes the remaining arguments to Vite. `--host 127.0.0.1` keeps the server on this machine, and `--strictPort` keeps it on the configured port `3000`.

Open [the development workspace](http://127.0.0.1:3000/). The [backend readiness endpoint](http://127.0.0.1:8731/ready) confirms whether FastAPI can use the configured database.

To generate a Distribution Board working design from source, open a project and go to **Requirements**. Save any changes with **Save draft**, then choose **Generate panel design**. Follow progress in **Activity & errors**, open **Review recompute effects**, and choose **Apply recompute proposal**. Applying the first design from **Requirements** opens **3D Assembly**. The toolbar and **Design** menu offer the same command, labeled **Recompute panel design** once a layout exists.

For **Tauri source development**, keep Terminal 1 running, stop the standalone Vite server with **Ctrl+C**, and run the following from `frontend/`. This requires Rust 1.90 or newer, the Tauri Linux build dependencies, and the staged Linux sidecar resource. [Tauri prerequisites](https://v2.tauri.app/start/prerequisites/)

```sh
npm run tauri dev
```

This starts Vite and opens the debug Tauri window. The window uses the backend you started separately in Terminal 1. If the staged resource is missing in a fresh Arch Linux x86_64 checkout, run these from the repository root before starting `tauri dev`.

```sh
backend/.venv/bin/python -m pip install -r backend/requirements-desktop.txt
backend/.venv/bin/python backend/tools/build_linux_release.py --sidecar-only
```

- The first command installs the desktop build dependencies into the backend environment.
- The second freezes, verifies and stages the sidecar at the path Tauri expects. `--sidecar-only` stages the executable for the build workflow.

## 2. Open and use the desktop application

### Prepare the AppImage

Close the development backend or previous desktop session before launching the review AppImage. The desktop application owns port `8731` while it runs. Start in the repository root and enter the release folder. A reviewer who has only the copied files should enter the folder containing the AppImage and its checksum instead.

```sh
cd frontend/src-tauri/target/p5-t11-part2c-lifecycle/release/bundle/appimage
sha256sum -c electrical-panel-design-frontend_0.1.0_amd64.sha256
chmod u+x electrical-panel-design-frontend_0.1.0_amd64.AppImage
```

- `cd` enters the Part 2C output folder.
- `sha256sum -c` compares the downloaded bytes with the checksum file. Continue after it reports `OK`. The reviewed AppImage SHA-256 is `c03f9e5a97ec6ac229a56b8fc52a8290196c4e60ad76f99c183651062e1d40e1`.
- `chmod u+x` gives your account permission to execute the AppImage. File transfer can clear this permission.

In the same Bash or Zsh terminal, define a launch command that uses a fresh extraction directory on your home filesystem. This is also the workaround for `Executable not found, make sure there is a line starting with 'Exec='` when `/tmp` holds an incomplete AppImage extraction.

```sh
panel_app="$PWD/electrical-panel-design-frontend_0.1.0_amd64.AppImage"
mkdir -p "$HOME/.cache"
panel_tmp=$(mktemp -d "$HOME/.cache/panelflow-appimage.XXXXXX")
panel_review() {
  env -u APPDIR -u APPIMAGE TMPDIR="$panel_tmp" "$panel_app" --appimage-extract-and-run "$@"
}
```

- `panel_app=...` stores the absolute path to the AppImage while you are in its folder.
- `mkdir -p "$HOME/.cache"` ensures the cache parent exists.
- `mktemp -d` creates a new private temporary directory for extraction. `panel_tmp` stores its path.
- The `panel_review` function unsets any inherited AppImage launcher paths for this invocation, points `TMPDIR` at the fresh directory, and runs the package in extract-and-run mode. `"$@"` passes through arguments such as `db status`. Define the function again when you open a new terminal.

### Check the profile and launch

For an independent review on your own machine, select a fresh profile directory **before** running the setup or launching. Use a dedicated database for this profile. To open an already configured desktop profile, keep that profile's existing `XDG_DATA_HOME` setting and skip the following command.

```sh
export XDG_DATA_HOME="$HOME/.local/share/panelflow-review"
```

`export XDG_DATA_HOME=...` selects a persistent data location for commands launched from this terminal. PanelFlow stores the profile and assets under its `com.jacob.panelstudio` subdirectory. Keep the same value for setup, CAD installation, and every subsequent launch of this review profile. The extraction directory is separate from these saved files.

```sh
panel_review db status
```

`db status` checks the current profile, PostgreSQL connection, schema, catalog, and asset root. If it reports `READY`, launch the window. If it reports `PROFILE_REQUIRED`, provision the database and logins in [section 4](#4-provision-an-isolated-local-postgresql-database), then run the one-time setup below. If it reports `DATABASE_UNAVAILABLE`, start the PostgreSQL service for that profile and check the connection again.

```sh
panel_review db setup
panel_review db status
panel_review
```

- `db setup` prompts privately for the database-owner and runtime connection URLs. It applies the bundled migrations, loads the catalog, and assigns the restricted runtime grants. Wait for `READY` before launching. Add `--sample-projects` to this one-time command if you want bundled demo projects.
- The second `db status` makes sure the provisioned profile is ready. For a deeper integrity check of saved assets and revision records, use `panel_review db verify`.
- `panel_review` with no subcommand opens the desktop window and starts the bundled backend. On later visits, start the same PostgreSQL service, select the same profile if you set one explicitly, and use this launch command.

### Use the workspace

1. Under **New project**, give the project a name, choose **Distribution Board**, and click **Create project**.
2. Open **Requirements**, enter the review inputs, and use **Save draft** or **Save project**. Return to the dashboard and click **Open** to check persistence.
3. In the Part 2C review AppImage, save any changes and choose **Recompute** in the toolbar or **Recompute saved document** in **Activity & errors**. Follow progress, open **Review recompute effects**, then choose **Apply recompute proposal**. Open the **3D Assembly** tab to view the working design. Publication is separate. To review saved exports, open or import a project that already has an eligible published revision.
4. For a saved revision, open **CAD jobs & documentation** to inspect and download available GLB, drawings, and other managed artifacts. Close and reopen PanelFlow to verify that the project and its files remain available.

If startup reports a port collision, check which process holds the port.

```sh
ss -ltnp 'sport = :8731'
```

`ss` lists listening TCP sockets on port `8731` and shows the owning process when your account has permission to see it. Close your own development backend or the other PanelFlow window normally, then retry. If PanelFlow is finishing an active job after close, allow the shutdown to finish before relaunching.

### Optional · Enable STEP export

Download `FreeCAD_1.0.2-conda-Linux-x86_64-py311.AppImage`. It carries FreeCAD 1.0.2, OCCT 7.8.1, and Python 3.11. Allow about 5 GiB for the first install if the archive, extraction, and application data share a filesystem. [Official FreeCAD 1.0.2 release](https://github.com/FreeCAD/FreeCAD/releases/expanded_assets/1.0.2)

With PanelFlow closed, adjust the path below if you saved the archive outside Downloads.

```sh
freecad_archive="$HOME/Downloads/FreeCAD_1.0.2-conda-Linux-x86_64-py311.AppImage"
sha256sum "$freecad_archive"
panel_review cad install "$freecad_archive"
panel_review cad verify
```

- `freecad_archive=...` saves the path of the downloaded file for the commands that follow.
- `sha256sum` prints the archive digest. Compare it with `e00be00ad9fdb12b05c5002bfd1aa2ea8126f2c1d4e2fb603eb7423b72904f61` before continuing.
- `cad install` checks the archive again, validates the extracted runtime and activates it after a successful probe.
- `cad verify` verifies the selected runtime, including a STEP export, preview mesh and independent reopen. Expect `AVAILABLE`. In the desktop workspace, **Verify native CAD** refreshes that capability for STEP jobs. [Native CAD installation guide](verification/p5-t11-part2b-native-install.md)

## 3. Share the desktop application with a friend

Send the verified AppImage, its matching `.sha256` file, and this guide together. The AppImage is about **195 MiB**. Use a private file link or USB drive and preserve the filename so the checksum command can find it. For a specific design to review, use **Export** in the project dashboard and send the resulting project JSON separately after checking its contents. Your friend opens it with **Import project**. Transfer only the intended files. Keep your PostgreSQL credentials, profile JSON, and local databases on your machine.

From the repository root, these commands assemble the handoff files in one directory. They copy files locally. You choose how to transfer that directory.

```sh
release=frontend/src-tauri/target/p5-t11-part2c-lifecycle/release/bundle/appimage
mkdir -p "$HOME/PanelFlow-review"
cp "$release/electrical-panel-design-frontend_0.1.0_amd64.AppImage" \
   "$release/electrical-panel-design-frontend_0.1.0_amd64.sha256" \
   docs/RUN_AND_REVIEW.md "$HOME/PanelFlow-review/"
```

- `release=...` records the location of the verified release files relative to the repository root.
- `mkdir -p` creates the handoff directory if it is missing.
- `cp` copies the AppImage, matching checksum, and guide into that directory.

On your friend's laptop, open a terminal and confirm the platform.

```sh
uname -m
cat /etc/os-release
cd "$HOME/PanelFlow-review"
```

- `uname -m` prints the CPU architecture. The pilot expects `x86_64`.
- `cat /etc/os-release` prints the Linux distribution identity. This guide's pilot target is Arch Linux.
- `cd` enters the copied folder. Adjust the path if the files were saved elsewhere.

Your friend can now follow [section 2](#2-open-and-use-the-desktop-application), starting with `sha256sum -c`, and use [section 4](#4-provision-an-isolated-local-postgresql-database) to set up their own database. The packaged backend is included. They can review the application with their own data without installing Python, Node.js, Rust, or the source repository. FreeCAD is a separate download for STEP review only.

Ask them to record whether setup reached `READY`, they could create and reopen a project, a second launch showed the profile-in-use message, and a normal close allowed immediate relaunch. For a supplied saved revision, also record which artifacts downloaded and whether STEP opened in a separate CAD session. Ask for exact error text and the AppImage checksum if something fails. Keep connection URLs and profile files private. Independent physical-machine acceptance and predecessor upgrade testing remain open for this candidate.

## 4. Provision an isolated local PostgreSQL database

If you already have a PostgreSQL 18 service, ask its administrator for a **new dedicated database** and the logins below. Use the host and port they give you. On a fresh Arch pilot laptop, the following option creates a separate, user-owned PostgreSQL 18 server on `127.0.0.1:55432`. It keeps the review database separate from any system service. Start by checking whether the server binaries are installed.

```sh
postgres --version
```

`postgres --version` shows the server binary's major version. Use a version 18 installation for the pilot. If PostgreSQL is missing on a fresh Arch laptop, check the official package version first. The following command installs PostgreSQL and performs a system package update, so run it only when you are ready to update that laptop. For an already managed PostgreSQL installation, ask its administrator to provide a version 18 service. [Arch Linux PostgreSQL package](https://archlinux.org/packages/extra/x86_64/postgresql/)

```sh
sudo pacman -Syu --needed postgresql
postgres --version
```

- `sudo pacman -Syu --needed postgresql` refreshes the package databases, updates the system packages, and installs PostgreSQL if needed.
- `postgres --version` confirms the installed major before you create the isolated data directory.

Run the next block as your ordinary user. Run `initdb` only when creating this isolated server for the first time. If the directory already has a PostgreSQL cluster, use its existing data as configured and run only the start command when it is stopped. If port `55432` is occupied, choose a free local port and use it consistently in `pg_ctl`, `psql`, and the URLs.

```sh
review_pg="$HOME/.local/share/panelflow-review-pg18"
mkdir -p "$review_pg"
chmod 700 "$review_pg"
initdb -D "$review_pg/data" -U panelflow_admin --encoding=UTF8 --locale=C --auth=scram-sha-256 --pwprompt
pg_ctl -D "$review_pg/data" -l "$review_pg/server.log" -o '-h 127.0.0.1 -p 55432 -c unix_socket_directories=' -w start
psql -X -h 127.0.0.1 -p 55432 -U panelflow_admin -d postgres -W
```

| Command | What it does |
| --- | --- |
| `review_pg=...` | Chooses a persistent data location under your home directory. |
| `mkdir -p "$review_pg"` | Creates the parent directory for this isolated PostgreSQL data and logs. |
| `chmod 700 "$review_pg"` | Restricts directory access to your OS account. |
| `initdb ...` | Initializes an empty UTF-8 database cluster, creates its administrator login, and prompts for that login's password. `--auth=scram-sha-256` enables password authentication. |
| `pg_ctl ... start` | Starts this cluster, writes its log to `server.log`, and waits for it to start. The `-o` options restrict it to loopback TCP on port `55432` and disable Unix sockets. |
| `psql ...` | Opens the `postgres` maintenance database as this cluster's admin. `-X` skips local `psql` startup scripts, and `-W` prompts for the password. Use this admin session only to provision the database and logins. |

[PostgreSQL `initdb`](https://www.postgresql.org/docs/18/app-initdb.html) · [PostgreSQL `pg_ctl`](https://www.postgresql.org/docs/18/app-pg-ctl.html)

### For desktop review

Inside the `psql` prompt, run this block once. Choose your own separate passwords at the two prompts. Use these example database and role names only if they are available on your server.

```sql
CREATE ROLE panelflow_review_owner LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
\password panelflow_review_owner
CREATE ROLE panelflow_review_runtime LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
\password panelflow_review_runtime
CREATE DATABASE panelflow_review OWNER panelflow_review_owner;
GRANT CONNECT ON DATABASE panelflow_review TO panelflow_review_runtime;
\q
```

- The first `CREATE ROLE` creates the setup owner login. Keep it for setup and migration.
- `\password panelflow_review_owner` sets its password interactively.
- The second `CREATE ROLE` creates a distinct runtime login with restricted privileges. Keep it free of role memberships and database or schema ownership.
- `\password panelflow_review_runtime` sets the runtime login's password interactively.
- `CREATE DATABASE` creates the empty review database and assigns ownership to the setup login.
- `GRANT CONNECT` lets the runtime login connect. The packaged `db setup` command grants and checks the required application permissions.
- `\q` exits `psql` and returns you to your shell.

At the two private `panel_review db setup` prompts, use these URL formats and replace each placeholder with that login's password. Percent-encode characters that have reserved meaning in a URL, such as `@`, `:`, `/`, `#`, and `%`, before inserting the password. Use the same database, host and port for both logins. [PostgreSQL connection URI rules](https://www.postgresql.org/docs/18/libpq-connect.html#LIBPQ-CONNSTRING-URIS)

```text
postgresql+psycopg://panelflow_review_owner:<encoded-owner-password>@127.0.0.1:55432/panelflow_review
postgresql+psycopg://panelflow_review_runtime:<encoded-runtime-password>@127.0.0.1:55432/panelflow_review
```

### For source development

To create a separate development database, use the admin `psql` session above and run this block instead. Run both provisioning blocks only if you want separate desktop review and development databases.

```sql
CREATE ROLE panelflow_dev LOGIN;
\password panelflow_dev
CREATE DATABASE panelflow_dev OWNER panelflow_dev;
\q
```

- `CREATE ROLE` creates a development login, and `\password` lets you set its password interactively.
- `CREATE DATABASE` creates a separate empty development database owned by that login.
- `\q` exits `psql`. Enter this development database's URL at the hidden prompt in [section 1](#1-run-the-project-for-development).

### Stop or restart this local server

After closing PanelFlow and any development backend that uses this database, run the following if you started the isolated server from this guide. Set `review_pg` as above first if you are in a new terminal.

```sh
pg_ctl -D "$review_pg/data" -m fast -w stop
```

`pg_ctl ... stop` stops only the PostgreSQL cluster at that data path and waits for it to exit. `-m fast` closes its connections and rolls back open transactions as part of shutdown. Saved database contents remain in place. On your next session, use the `pg_ctl ... start` command above before launching PanelFlow. [PostgreSQL shutdown modes](https://www.postgresql.org/docs/18/app-pg-ctl.html)
