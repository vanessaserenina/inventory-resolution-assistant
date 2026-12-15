"""Build the local invoice workspace and start its API and worker."""
import argparse
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import sys
import venv


ROOT = Path(__file__).resolve().parent


def install_if_changed(directory, inputs, command):
    digest = hashlib.sha256()
    for path in inputs:
        digest.update(path.read_bytes())
    stamp = directory / ".fern-dependencies"
    if not stamp.exists() or stamp.read_text() != digest.hexdigest():
        subprocess.run(command, cwd=ROOT, check=True)
        stamp.write_text(digest.hexdigest())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--round", type=int, default=1, help="Use an unused positive number for a fresh case.")
    parser.add_argument("--port", type=int, default=8100)
    parser.add_argument("--offline", action="store_true", help="Use the offline interpreter without model calls.")
    options = parser.parse_args()
    if not options.offline and not os.getenv("OPENAI_API_KEY", "").strip():
        parser.error("Set OPENAI_API_KEY for the AI agent, open https://p01--fern-invoice-desk--gjxql9d9vc4s.code.run/ "
                     "or use --offline for local practice.")
    os.environ["DESK_ROUTER"] = "fixed" if options.offline else "openai"
    if not options.offline:
        os.environ.setdefault("DESK_DEMO_STORAGE", str(ROOT / ".demo" / "agent-rounds"))
    if options.round < 1 or not 1 <= options.port <= 65535:
        parser.error("Choose a positive round number and a port between 1 and 65535.")
    npm = shutil.which("npm.cmd" if os.name == "nt" else "npm")
    if sys.version_info < (3, 12) or not npm or not shutil.which("node"):
        parser.error("Install Python 3.12 and Node.js 22 with npm before running the demo.")
    runtime = ROOT / ".demo" / "runtime"
    python = runtime / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    if not python.is_file():
        print("Preparing a local Python environment…", flush=True)
        venv.create(runtime, with_pip=True)
    install_if_changed(runtime, [ROOT / "requirements.txt"],
                       [python, "-m", "pip", "install", "-r", "requirements.txt"])
    frontend = ROOT / "frontend"
    install_if_changed(frontend / "node_modules", [frontend / "package.json", frontend / "package-lock.json"],
                       [npm, "ci", "--prefix", "frontend", "--no-audit", "--no-fund"])
    subprocess.run([npm, "run", "build", "--prefix", "frontend"], cwd=ROOT, check=True)
    print(f"Opening round {options.round}. Visit http://127.0.0.1:{options.port} when the server starts.", flush=True)
    return subprocess.call([python, "-m", "phase10.release", "--round", str(options.round),
                            "--port", str(options.port)], cwd=ROOT)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except subprocess.CalledProcessError as error:
        sys.exit(f"Setup failed. Check the error above and rerun after correcting it ({error.returncode}).")
    except KeyboardInterrupt:
        pass
