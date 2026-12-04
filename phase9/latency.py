"""Time actual clerk-visible outcomes for each event in a separate browser replay."""
import argparse
import contextlib
import json
import os
import shutil
import socket
import subprocess
import tempfile
import threading
import time
from pathlib import Path

import httpx
import uvicorn
from alembic import command
from alembic.config import Config

from desk import api
from desk.db import ROOT, engine_for_demo
from desk.seed import WORKSPACE, OPERATOR
from phase0.replay import BENCH, DEV, RUNNER, catalog, digest, read
from phase9.run import hosted_preflight, reference_categories, replay
from phase9.provenance import check_config, manifest_path, run_config, trace_digest, write_browser_manifest


@contextlib.contextmanager
def observer(url):
    env = {k:v for k,v in os.environ.items() if k.upper()!="OPENAI_API_KEY"}
    with subprocess.Popen(["node",str(ROOT/"phase9/render.cjs"),url],stdin=subprocess.PIPE,
                          stdout=subprocess.PIPE,text=True,encoding="utf8",env=env) as node:
        try:
            if node.stdout.readline().strip() != "ready":
                raise RuntimeError("Chrome startup failed")
            def observe(receipt, run, arrival):
                node.stdin.write(json.dumps(dict(case=receipt["case_id"],message=receipt["receipt_id"],
                                                 run=run["id"],status=run["status"]))+"\n")
                node.stdin.flush()
                observed = json.loads(node.stdout.readline())
                return dict(**observed, ms=round(1000*(time.perf_counter()-arrival)))
            yield observe
        finally:
            node.stdin.close()
            try:
                node.wait(timeout=10)
            except subprocess.TimeoutExpired:
                node.kill()


def measure(thread, records, dbpath, categories):
    os.environ["DESK_DB"] = str(dbpath)
    engine = engine_for_demo()
    original_account = api.ACCOUNT
    api.ACCOUNT = thread["account"]
    def connection():
        with engine.begin() as db:
            yield db
    api.app.dependency_overrides[api.connection] = connection
    try:
        with engine.begin() as db:
            db.exec_driver_sql("INSERT INTO workspace VALUES (?,?)",(WORKSPACE, OPERATOR))
            db.exec_driver_sql("INSERT INTO customer VALUES (?,?)",(WORKSPACE, api.ACCOUNT))
        with socket.socket() as sock:
            sock.bind(("127.0.0.1",0))
            url = f"http://127.0.0.1:{sock.getsockname()[1]}"
            server = uvicorn.Server(uvicorn.Config(api.app,log_level="error"))
            serving = threading.Thread(target=server.run,kwargs={"sockets":[sock]})
            serving.start()
            try:
                deadline = time.monotonic()+10
                while not server.started:
                    if time.monotonic()>deadline:
                        raise TimeoutError("Server startup")
                    time.sleep(.02)
                with httpx.Client(base_url=url) as client, observer(url) as observe:
                    client.post("/session").raise_for_status()
                    steps = []
                    try:
                        replay(client,engine,thread,records,steps,categories,observe)
                    except Exception as exc:
                        # Retain already observed events and count every missing event as a miss.
                        failure = dict(failed=True,error=type(exc).__name__)
                        if steps:
                            steps[-1].setdefault("browser",failure)
                        for index in range(len(steps)+1,len(thread["events"])+1):
                            steps.append(dict(event=index,imports=[],browser=failure))
                    return [dict(event=s["event"],rejected=[r["ref"] for r in s["imports"]
                                 if r["status"]!=200],**s.get("browser",{"failed":True,"error":"Missing observation"})) for s in steps]
            finally:
                server.should_exit=True
                serving.join()
    finally:
        api.ACCOUNT = original_account
        api.app.dependency_overrides.pop(api.connection)
        engine.dispose()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("variant",choices=("fixed","openai"))
    parser.add_argument("output",type=Path)
    parser.add_argument("--suite",choices=("development","benchmark"),default="benchmark")
    parser.add_argument("--threads",nargs="+",help="Optional subset for a labeled supplemental run")
    parser.add_argument("--trace", type=Path, help="Completed API trace for this measurement")
    args = parser.parse_args()
    folder = DEV if args.suite=="development" else RUNNER
    base = DEV if folder==DEV else BENCH
    if args.suite == "benchmark" and not args.trace:
        parser.error("Benchmark timing requires --trace from the same evaluation")
    if args.trace:
        if manifest_path(args.output).exists():
            parser.error("Browser manifest already exists")
        config = run_config(args.suite, args.variant, base/"manifest.json")
        with args.trace.open(encoding="utf8") as stream:
            check_config(json.loads(stream.readline()), config)
        trace_sha256 = trace_digest(args.trace)
    manifest = read(base/"manifest.json")
    for name, expected in manifest["files" if folder==DEV else "inputs"].items():
        if digest(base/name)!=expected:
            raise SystemExit("Input integrity error: "+name)
    os.environ.update(DESK_ROUTER=args.variant,DESK_WINDOW_DAYS="90")
    if args.variant=="openai":
        hosted_preflight()
    paths = sorted((folder/"threads").glob("*.json"))
    if args.threads:
        if set(args.threads)-{p.stem for p in paths}:
            parser.error("Unknown thread")
        paths = [p for p in paths if p.stem in args.threads]
    records = catalog(folder)
    with tempfile.TemporaryDirectory() as tmp, args.output.open("x",encoding="utf8") as out:
        template = Path(tmp)/"template.sqlite"
        os.environ["DESK_DB"] = str(template)
        command.upgrade(Config(str(ROOT/"alembic.ini")),"head")
        for path in paths:
            target = Path(tmp)/(path.stem+".sqlite")
            shutil.copyfile(template,target)
            try:
                events=measure(read(path),records,target,reference_categories(folder,path.stem))
                result=dict(**events[0],events=events)
            except (subprocess.SubprocessError,TimeoutError,RuntimeError,ValueError,httpx.HTTPError) as exc:
                result=dict(error=type(exc).__name__,failed=True)
            out.write(json.dumps(dict(thread=path.stem,variant=args.variant,**result))+"\n")
            out.flush()
    if args.trace:
        write_browser_manifest(args.output, trace_sha256, config)


if __name__=="__main__":
    main()
