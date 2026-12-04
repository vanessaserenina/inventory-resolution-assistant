"""Measure intake-to-render latency against a fresh local desk per thread."""
import argparse
import asyncio
import csv
import io
import json
import os
import shutil
import socket
import subprocess
import tempfile
import threading
import time
from pathlib import Path

import uvicorn
from alembic import command
from alembic.config import Config

from desk import api, runs
from desk.db import ROOT, engine_for_demo
from desk.seed import WORKSPACE, OPERATOR
from phase9.run import hosted_preflight
from phase0.replay import BENCH, RUNNER, catalog, digest, read, snapshot


def measure(thread, records, dbpath):
    os.environ["DESK_DB"] = str(dbpath)
    engine = engine_for_demo()
    api.ACCOUNT = thread["account"]
    def connection():
        with engine.begin() as db:
            yield db
    api.app.dependency_overrides[api.connection] = connection
    with engine.begin() as db:
        db.exec_driver_sql("INSERT INTO workspace VALUES (?,?)", (WORKSPACE, OPERATOR))
        db.exec_driver_sql("INSERT INTO customer VALUES (?,?)", (WORKSPACE, api.ACCOUNT))
    stop = threading.Event()
    def worker():
        while not stop.is_set():
            if not asyncio.run(runs.process(engine, "latency")):
                stop.wait(.4)
    exports = []
    prefix = snapshot(thread, records, 1)
    for row in prefix["records"].values():
        buf = io.StringIO(newline="")
        writer = csv.DictWriter(buf, fieldnames=row["fields"])
        writer.writeheader()
        writer.writerow(row["fields"])
        exports.append(dict(adapter=row["adapter"],filename=row["export"],content=buf.getvalue()))
    with socket.socket() as sock:
        sock.bind(("127.0.0.1",0))
        server = uvicorn.Server(uvicorn.Config(api.app,log_level="error"))
        serving = threading.Thread(target=server.run,kwargs={"sockets":[sock]})
        working = threading.Thread(target=worker)
        serving.start()
        working.start()
        try:
            deadline = time.monotonic()+10
            while not server.started:
                if time.monotonic()>deadline:
                    raise TimeoutError("Server startup")
                time.sleep(.02)
            payload = dict(url=f"http://127.0.0.1:{sock.getsockname()[1]}", exports=exports,
                           event=prefix["messages"][0], variant=os.environ["DESK_ROUTER"])
            result = subprocess.run(["node",str(ROOT/"phase9/render.cjs")],input=json.dumps(payload),
                                    capture_output=True,text=True,encoding="utf8",timeout=60,check=True)
            return json.loads(result.stdout)
        finally:
            stop.set()
            server.should_exit = True
            working.join()
            serving.join()
            api.app.dependency_overrides.pop(api.connection)
            engine.dispose()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("variant", choices=("fixed", "openai"))
    parser.add_argument("output",type=Path)
    args = parser.parse_args()
    os.environ.update(DESK_ROUTER=args.variant,DESK_WINDOW_DAYS="90")
    for name, expected in read(BENCH/"manifest.json")["inputs"].items():
        if digest(BENCH/name) != expected:
            raise SystemExit("Input integrity error: "+name)
    if args.variant == "openai":
        print(hosted_preflight())
    records = catalog(RUNNER)
    with tempfile.TemporaryDirectory() as tmp, args.output.open("x",encoding="utf8") as out:
        template = Path(tmp)/"template.sqlite"
        os.environ["DESK_DB"] = str(template)
        command.upgrade(Config(str(ROOT/"alembic.ini")),"head")
        for path in sorted((RUNNER/"threads").glob("*.json")):
            target = Path(tmp)/(path.stem+".sqlite")
            shutil.copyfile(template,target)
            try:
                result = measure(read(path),records,target)
            except (subprocess.SubprocessError, TimeoutError) as exc:
                result = dict(error=type(exc).__name__)
            out.write(json.dumps(dict(thread=path.stem,**result))+"\n")
            out.flush()


if __name__ == "__main__":
    main()
