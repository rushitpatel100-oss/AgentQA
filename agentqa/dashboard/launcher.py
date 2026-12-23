"""Cross-platform, loopback-only dashboard startup with atomic port allocation."""
import argparse
import errno
import json
import os
from pathlib import Path
import socket
import threading
import time
from http.client import HTTPConnection, HTTPException
import uuid
import webbrowser

HOST = "127.0.0.1"
DEFAULT_PORT = 8769
ROOT = Path(__file__).resolve().parents[2]
SESSION_PATH = "/api/launcher-session"


def reserve_socket(preferred=DEFAULT_PORT, fallback=True):
    """Hold the actual listening socket; never probe and release a free port."""
    if not 1024 <= preferred <= 65535:
        raise ValueError("Preferred port must be between 1024 and 65535.")
    for port in (preferred, 0) if fallback else (preferred,):
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            sock.bind((HOST, port))
            sock.listen()
            return sock
        except OSError:
            sock.close()
            if port == 0 or not fallback:
                raise


def try_lock(path):
    """Return a held OS file lock, or None if another launch owns the workspace."""
    handle = Path(path).open("a+b")
    try:
        if os.name == "nt":
            import msvcrt
            if handle.seek(0, os.SEEK_END) == 0:
                handle.write(b"\0")
                handle.flush()
            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        return handle
    except OSError as exc:
        handle.close()
        if exc.errno in (errno.EACCES, errno.EAGAIN, errno.EDEADLK):
            return None
        raise


def open_dashboard(url, browser=True):
    print(f"AgentQA Workbench: {url}", flush=True)
    if browser:
        try:
            webbrowser.open(url)
        except (OSError, webbrowser.Error):
            # The URL remains usable when no browser is configured.
            pass


def existing_session(info, timeout=10):
    """Verify the exact live session before opening its URL, never an unrelated app."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            record = json.loads(Path(info).read_text(encoding="utf-8"))
            port, session = record["port"], record["session"]
            if type(port) is not int or not 1024 <= port <= 65535:
                raise ValueError("Invalid session port")
            if uuid.UUID(hex=session).hex != session:
                raise ValueError("Invalid session identity")
            conn = HTTPConnection(HOST, port, timeout=0.5)
            try:
                conn.request("GET", SESSION_PATH)
                response = conn.getresponse()
                if response.status == 200 and json.loads(response.read(1024)) == {"session": session}:
                    return f"http://{HOST}:{port}/#portfolio"
            finally:
                conn.close()
        except (OSError, HTTPException, ValueError, KeyError, TypeError, AttributeError):
            pass
        time.sleep(0.15)
    return None


def launch(preferred=DEFAULT_PORT, *, browser=True, fallback=True, root=ROOT):
    import uvicorn
    from .app import create_dashboard

    root = Path(root).resolve()
    workspace = root / "runs" / "dashboard"
    workspace.mkdir(parents=True, exist_ok=True)
    info = workspace / ".launcher-session.json"
    lock = try_lock(workspace / ".launcher.lock")
    if lock is None:
        url = existing_session(info)
        if url:
            print("AgentQA is already running. Reopening its dashboard.", flush=True)
            open_dashboard(url, browser)
            return 0
        print("AgentQA is starting or stopping. Please try again shortly.", flush=True)
        return 1

    stop = threading.Event()
    announcer = None
    try:
        with reserve_socket(preferred, fallback) as sock:
            port = sock.getsockname()[1]
            if port != preferred:
                print(f"AgentQA selected an available port automatically: {port}", flush=True)
            session = uuid.uuid4().hex
            app = create_dashboard(workspace=workspace, report_root=root / "reports")

            @app.get(SESSION_PATH, include_in_schema=False)
            def launcher_session():
                return {"session": session}

            # Write session metadata while holding the workspace lock.
            tmp = info.with_suffix(".tmp")
            tmp.write_text(json.dumps({"port": port, "session": session}), encoding="utf-8")
            tmp.replace(info)
            server = uvicorn.Server(uvicorn.Config(app, host=HOST, port=port, workers=1))

            def announce_when_ready():
                while not stop.wait(0.05):
                    if server.started:
                        open_dashboard(f"http://{HOST}:{port}/#portfolio", browser)
                        return

            announcer = threading.Thread(target=announce_when_ready, daemon=True)
            announcer.start()
            try:
                server.run(sockets=[sock])
            except KeyboardInterrupt:
                pass
            return 0 if server.started else 1
    finally:
        stop.set()
        if announcer is not None:
            announcer.join(timeout=1)
        info.unlink(missing_ok=True)
        lock.close()


def main():
    parser = argparse.ArgumentParser(description="Start the AgentQA local workbench")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT, help="Preferred port; fallback is automatic")
    parser.add_argument("--no-browser", action="store_true", help="Print URL without opening a browser")
    args = parser.parse_args()
    try:
        return launch(args.port, browser=not args.no_browser)
    except (OSError, ValueError) as exc:
        parser.exit(1, f"AgentQA could not start: {exc}\n")


if __name__ == "__main__":
    raise SystemExit(main())
