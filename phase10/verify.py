"""Rehearse both choices in new browsers, restart the service, then start a fresh round."""
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from urllib.error import URLError
from urllib.request import urlopen

from desk.db import ROOT


def main():
    with tempfile.TemporaryDirectory() as directory, socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        sock.close()
        origin = f"http://127.0.0.1:{port}"
        env = {**os.environ, "DESK_JUDGE_STORAGE": directory, "DESK_ROUTER": "fixed"}
        env.pop("DESK_JUDGE_PASSWORD_FILE", None)
        env.pop("OPENAI_API_KEY", None)
        for number, stage in ((1, "transit"), (1, "recovered"), (2, "shortage")):
            log = Path(directory) / f"{stage}.log"
            with log.open("wb") as output:
                service = subprocess.Popen([sys.executable, "-m", "phase10.release", "--round", str(number),
                                           "--port", str(port)], cwd=ROOT, env=env, stdout=output, stderr=output)
                try:
                    deadline = time.monotonic() + 60
                    while service.poll() is None and time.monotonic() < deadline:
                        try:
                            with urlopen(origin, timeout=2) as response:
                                if response.status == 200:
                                    break
                        except (URLError, TimeoutError):
                            time.sleep(.2)
                    else:
                        raise RuntimeError(log.read_text(errors="replace")[-2000:])
                    subprocess.run([shutil.which("node") or "node", "frontend/judging-exit.mjs", origin, stage],
                                   cwd=ROOT, check=True, timeout=150, env=env)
                finally:
                    if os.name == "nt":
                        # Windows venv launchers delegate to a child interpreter. Crash the whole test service.
                        subprocess.run(["taskkill", "/PID", str(service.pid), "/T", "/F"],
                                       stdout=subprocess.DEVNULL, check=False)
                    else:
                        service.kill()
                    service.wait(timeout=30)


if __name__ == "__main__":
    main()
