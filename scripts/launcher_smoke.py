"""Live dashboard launch acceptance check for isolated cross-platform CI runners."""
import argparse
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time
from urllib.request import ProxyHandler, build_opener

ROOT = Path(__file__).resolve().parents[1]
HOST = "127.0.0.1"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--bootstrap", action="store_true", help="Exercise the first-run environment installer")
    args = parser.parse_args()
    if (ROOT / "runs/dashboard/.launcher-session.json").exists():
        raise SystemExit("Use an isolated checkout for launcher smoke testing.")
    opener = build_opener(ProxyHandler({}))
    with socket.socket() as occupied, tempfile.TemporaryDirectory() as tmp:
        occupied.bind((HOST, 0))
        occupied.listen()
        preferred = occupied.getsockname()[1]
        cmd = [sys.executable] + (["start_agentqa.py"] if args.bootstrap else
                                  ["-m", "agentqa.dashboard.launcher"])
        cmd += ["--port", str(preferred), "--no-browser"]
        info = ROOT / "runs/dashboard/.launcher-session.json"
        log_path = Path(tmp) / "launch.log"
        with log_path.open("w+", encoding="utf-8") as log:
            proc = subprocess.Popen(cmd, cwd=ROOT, stdout=log, stderr=subprocess.STDOUT)
            try:
                deadline = time.monotonic() + (240 if args.bootstrap else 30)
                while time.monotonic() < deadline:
                    if proc.poll() is not None:
                        raise RuntimeError(f"Launcher exited early: {proc.returncode}")
                    try:
                        record = json.loads(info.read_text(encoding="utf-8"))
                        port = record["port"]
                        assert port != preferred, "Occupied port was not avoided"
                        base = f"http://{HOST}:{port}"
                        with opener.open(base + "/api/config", timeout=1) as response:
                            config = json.load(response)
                        assert config["version"] and config["cases"]
                        with opener.open(base + "/", timeout=1) as response:
                            assert response.status == 200
                        break
                    except (OSError, ValueError, KeyError):
                        time.sleep(0.2)
                else:
                    raise RuntimeError("Dashboard did not become ready.")
                duplicate = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, timeout=30)
                assert duplicate.returncode == 0, duplicate.stderr
                assert "already running" in duplicate.stdout and base in duplicate.stdout
                assert occupied.getsockname() == (HOST, preferred)
                assert proc.poll() is None
                with opener.open(base + "/api/config", timeout=1) as response:
                    assert response.status == 200
                print("PASS: automatic port fallback, real dashboard HTTP, existing-session reuse")
            except Exception:
                log.flush()
                print(log_path.read_text(encoding="utf-8"), file=sys.stderr)
                raise
            finally:
                if proc.poll() is None:
                    if os.name == "nt":
                        # Terminate only our isolated test process tree (bootstrap + server).
                        subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"],
                                       capture_output=True, timeout=15)
                    else:
                        proc.terminate()
                    try:
                        proc.wait(timeout=15)
                    except subprocess.TimeoutExpired:
                        proc.kill()
                        proc.wait(timeout=10)


if __name__ == "__main__":
    main()
