import argparse
import json
import multiprocessing
import os
from pathlib import Path
import re
import socket
import sys
import threading


def build_info():
    path = Path(__file__).with_name('panel-build.json')
    return json.loads(path.read_text()) if path.is_file() else {'source_revision': 'development'}


def self_test():
    # Exercise collected native extensions and backend/lazy import entry points.
    import psycopg
    from ortools.sat.python import cp_model
    from shapely.geometry import Point
    from sqlalchemy.dialects.postgresql import psycopg as dialect
    from app.main import app
    from app.geometry.step_export import VERSION
    from app.geometry.step_import import ImportAlignment
    from app.geometry.native_runtime import manifest
    from app.persistence.desktop_setup import SCHEMA_HEAD
    from app.persistence.manage import alembic_config
    from app.services.stages.cache import ADAPTERS
    from alembic.script import ScriptDirectory

    assert psycopg.pq.__impl__ == 'binary'
    assert cp_model.CpSolver().solve(cp_model.CpModel()) == cp_model.OPTIMAL
    assert Point(0, 0).buffer(1).area > 0
    assert dialect.dialect and app.routes and VERSION and ImportAlignment and ADAPTERS
    assert 'usr/bin/freecadcmd' in manifest()[1]
    assert ScriptDirectory.from_config(alembic_config(None)).get_current_head() == SCHEMA_HEAD
    print(json.dumps(build_info(), sort_keys=True))

def exit_when_parent_dies(server, desktop_draining):
    sys.stdin.read()       # returns when Tauri closes the pipe
    if desktop_draining is not None:
        desktop_draining.set()
        runner = getattr(server.config.app.state, 'cad_executor', None)
        if runner is not None:
            runner.begin_drain()
    server.should_exit = True

if __name__ == "__main__":
    multiprocessing.freeze_support()   # required for frozen apps on Windows
    if sys.argv[1:2] == ['db']:
        from app.persistence.desktop_setup import main
        sys.exit(main(sys.argv[2:]))
    if sys.argv[1:2] == ['cad']:
        from app.geometry.native_management import main
        sys.exit(main(sys.argv[2:]))
    p = argparse.ArgumentParser()
    p.add_argument("--port", type=int, default=8731)
    p.add_argument("--data-dir", default=None)
    p.add_argument("--exit-on-stdin-close", action="store_true")
    p.add_argument('--build-info', action='store_true')
    p.add_argument('--self-test', action='store_true')
    p.add_argument('--profile-required', action='store_true')
    p.add_argument('--listener-fd', type=int, help=argparse.SUPPRESS)
    args = p.parse_args()

    if args.build_info:
        print(json.dumps(build_info(), sort_keys=True))
        sys.exit(0)
    if args.self_test:
        self_test()
        sys.exit(0)

    proof = os.environ.pop('PANEL_DESKTOP_PROOF', None)
    listener = None
    if args.listener_fd is not None:
        if (not args.exit_on_stdin_close or not args.profile_required or not args.data_dir
                or args.listener_fd < 3 or not re.fullmatch(r'[0-9a-f]{64}', proof or '')):
            p.error('Invalid desktop listener handoff.')
        try:
            listener = socket.socket(fileno=args.listener_fd)
            listener.set_inheritable(False)
            if (listener.family != socket.AF_INET or listener.type != socket.SOCK_STREAM
                    or listener.getsockname() != ('127.0.0.1', 8731)
                    or not listener.getsockopt(socket.SOL_SOCKET, socket.SO_ACCEPTCONN)):
                raise ValueError
        except (ValueError, OSError):
            p.error('Invalid desktop listener handoff.')

    import uvicorn
    if args.data_dir:
        os.environ["PANEL_DATA_DIR"] = args.data_dir
    from app.main import app
    if args.profile_required:
        if not args.data_dir:
            p.error('--profile-required needs --data-dir')
        app.state.desktop_profile_directory = Path(args.data_dir)
    app.state.desktop_launch_proof = proof if listener else None
    app.state.desktop_draining = threading.Event() if listener else None
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=args.port, log_level="info",
                                          timeout_graceful_shutdown=5 if listener else None))
    if args.exit_on_stdin_close:
        threading.Thread(target=exit_when_parent_dies, args=(server, app.state.desktop_draining), daemon=True).start()
    server.run(sockets=[listener] if listener else None)
