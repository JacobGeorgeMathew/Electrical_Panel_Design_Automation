import argparse, multiprocessing, os, sys, threading
import uvicorn

def exit_when_parent_dies(server):
    sys.stdin.read()       # returns when Tauri closes the pipe
    # Let the ASGI lifespan stop the queue consumer and reap bounded workers.
    # Immediate os._exit would orphan an active native process group.
    server.should_exit = True

if __name__ == "__main__":
    multiprocessing.freeze_support()   # required for frozen apps on Windows
    p = argparse.ArgumentParser()
    p.add_argument("--port", type=int, default=8731)
    p.add_argument("--data-dir", default=None)
    p.add_argument("--exit-on-stdin-close", action="store_true")
    args = p.parse_args()

    if args.data_dir:
        os.environ["PANEL_DATA_DIR"] = args.data_dir
    from app.main import app
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=args.port, log_level="info"))
    if args.exit_on_stdin_close:
        threading.Thread(target=exit_when_parent_dies, args=(server,), daemon=True).start()
    server.run()
