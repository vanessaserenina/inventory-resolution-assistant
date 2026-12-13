"""Exercise the private QA scenarios and the public UI with an offline provider."""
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
        env = {**os.environ, "DESK_DEMO_STORAGE": directory, "DESK_ROUTER": "fixed"}
        env.pop("DESK_DEMO_PASSWORD_FILE", None)
        env.pop("OPENAI_API_KEY", None)
        for number, stage in ((1, "transit"), (1, "recovered"), (2, "shortage"), (3, "public")):
            log = Path(directory) / f"{stage}.log"
            with log.open("wb") as output:
                command = ["phase10.release", "--round", str(number), "--port", str(port)]
                if stage == "public":
                    command = ["phase10.verify", "--offline-server", str(port)]
                    env["DESK_ROUTER"] = "openai"
                service = subprocess.Popen([sys.executable, "-m", *command], cwd=ROOT, env=env,
                                           stdout=output, stderr=output)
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
                    subprocess.run([shutil.which("node") or "node", "frontend/guided-exit.mjs", origin, stage],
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
    if sys.argv[1:2] == ["--offline-server"]:
        from phase10 import public
        from desk.routing import fixed

        os.environ["OPENAI_API_KEY"] = "test-only"
        async def first_timeout(context):
            public.responses = fixed
            raise TimeoutError("offline timeout")

        public.responses = first_timeout
        with tempfile.TemporaryDirectory() as folder:
            public.uvicorn.run(public.create_app(Path(folder)), host="127.0.0.1", port=int(sys.argv[2]))
    else:
        main()
