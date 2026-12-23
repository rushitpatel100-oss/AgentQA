"""One-command launcher for Windows, macOS and Linux; standard library bootstrap."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import venv

ROOT = Path(__file__).resolve().parent
REQUIREMENTS = ROOT / "requirements.txt"
ENV = ROOT / ".venv"


def python_in_env():
    return ENV / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def ensure_environment():
    if not (3, 12) <= sys.version_info[:2] < (3, 15):
        raise RuntimeError("Install Python 3.12 (recommended), 3.13 or 3.14.")
    python = python_in_env()
    if not python.is_file():
        print("Preparing the AgentQA local Python environment...", flush=True)
        venv.EnvBuilder(with_pip=True).create(ENV)
    # Check direct dependency pins without making a network request.
    pins = dict(line.strip().split("==", 1) for line in REQUIREMENTS.read_text().splitlines()
                if line.strip() and not line.lstrip().startswith("#"))
    probe = (
        "import importlib.metadata as m, json, sys;"
        " assert (3,12)<=sys.version_info[:2]<(3,15);"
        " installed={d.metadata['Name'].lower():d.version for d in m.distributions()};"
        " sys.exit(0 if all(installed.get(k.lower())==v for k,v in json.loads(sys.argv[1]).items()) else 1)"
    )
    installed = subprocess.run([str(python), "-c", probe, json.dumps(pins)], cwd=ROOT)
    if installed.returncode:
        print("Installing AgentQA dependencies...", flush=True)
        subprocess.run([str(python), "-m", "pip", "install", "-r", str(REQUIREMENTS)],
                       cwd=ROOT, check=True)
    return python


def main():
    parser = argparse.ArgumentParser(description="Launch AgentQA on Windows, macOS or Linux")
    parser.add_argument("--port", type=int, default=8769, help="Preferred port; fallback is automatic")
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args()
    if not 1024 <= args.port <= 65535:
        parser.error("Preferred port must be between 1024 and 65535.")
    try:
        python = ensure_environment()
        command = [str(python), "-m", "agentqa.dashboard.launcher", "--port", str(args.port)]
        if args.no_browser:
            command.append("--no-browser")
        os.chdir(ROOT)
        # On POSIX, replace the bootstrap so signals reach the server directly.
        if os.name != "nt":
            os.execv(str(python), command)
        return subprocess.call(command, cwd=ROOT)
    except KeyboardInterrupt:
        return 130
    except (OSError, RuntimeError, subprocess.CalledProcessError) as exc:
        parser.exit(1, f"AgentQA setup could not complete: {exc}\n")


if __name__ == "__main__":
    raise SystemExit(main())
