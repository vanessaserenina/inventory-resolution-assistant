"""Replay prefixes through the desk API. The runner has no evaluator-key dependency."""
import argparse
import asyncio
import csv
import io
import json
import os
import platform
import shutil
import sqlite3
import subprocess
import tempfile
import time
from pathlib import Path
from importlib.metadata import version

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient

from desk import api, runs
from desk.db import ROOT, engine_for_demo
from desk.seed import OPERATOR, WORKSPACE
from desk.routing import smoke
from phase0.replay import BENCH, DEV, RUNNER, catalog, digest, read, snapshot


def replay(client, engine, thread, records, steps):
    for index, event in enumerate(thread["events"], 1):
        visible = snapshot(thread, records, index)
        imports = []
        for ref in event["source_refs"]:
            row = visible["records"][ref]
            buf = io.StringIO(newline="")
            writer = csv.DictWriter(buf, fieldnames=row["fields"])
            writer.writeheader()
            writer.writerow(row["fields"])
            started = time.perf_counter()
            response = client.post("/imports", json=dict(adapter=row["adapter"], filename=row["export"],
                                                         content=buf.getvalue()))
            imports.append(dict(ref=ref, adapter=row["adapter"], status=response.status_code,
                                detail=response.json().get("detail"), ms=round(1000*(time.perf_counter()-started), 2)))
        started = time.perf_counter()
        payload = {k:event[k] for k in ("message_id", "sender", "text")}
        response = client.post("/inbox/events", json=dict(**payload, thread_ref=thread["thread_id"],
                                                          message_date="2026-12-03"))
        response.raise_for_status()
        receipt = response.json()
        asyncio.run(runs.process(engine, "phase9"))
        response = client.get("/cases/" + receipt["case_id"])
        response.raise_for_status()
        view = response.json()
        run = next(r for r in view["runs"] if r["message"] == receipt["receipt_id"])
        steps.append(dict(event=index, imports=imports, api_ms=round(1000*(time.perf_counter()-started), 2),
                          status=run["status"], error=run["error"], shortlist=run["shortlist"],
                          decision=run["result"], trace={k:v for k,v in run["trace"].items() if k!="response_id"},
                          state=view["state"],
                          issues=view["issues"], receipts=len(view["decisions"])))



def hosted_preflight():
    # A returned but invalid routing decision verifies transport. Keep that
    # failure visible and apply normal validation to every benchmark response.
    try:
        asyncio.run(smoke())
    except ValueError as exc:
        return {"provider_reached": True, "validation_error": str(exc)}
    return {"provider_reached": True, "validation_error": None}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("suite", choices=("development","benchmark"))
    parser.add_argument("variant", choices=("fixed","openai"))
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    folder = DEV if args.suite == "development" else RUNNER
    manifest = read(DEV/"manifest.json" if folder == DEV else BENCH/"manifest.json")
    base = DEV if folder == DEV else BENCH
    for name, expected in manifest["files" if folder == DEV else "inputs"].items():
        if digest(base/name) != expected:
            raise SystemExit("Input integrity error: "+name)
    os.environ["DESK_ROUTER"] = args.variant
    os.environ["DESK_WINDOW_DAYS"] = "90"
    preflight = None
    if args.variant == "openai":
        if not os.getenv("OPENAI_API_KEY"):
            raise SystemExit("Hosted smoke requires server-side OPENAI_API_KEY.")
        preflight = hosted_preflight()
    records = catalog(folder)
    with args.output.open("x", encoding="utf8") as output, tempfile.TemporaryDirectory() as tmp:
        def emit(obj):
            output.write(json.dumps(obj, separators=(",",":"))+"\n")
            output.flush()
        emit(dict(suite=args.suite, variant=args.variant, preflight=preflight, host=platform.platform(),
                  python=platform.python_version(), packages={p:version(p) for p in ("fastapi","sqlalchemy","openai")},
                  sqlite=sqlite3.sqlite_version, runner_sha256=digest(Path(__file__)),
                  revision=subprocess.check_output(["git","rev-parse","HEAD"], cwd=ROOT,text=True).strip(),
                  input_digest=manifest.get("sha256",{}).get("inputs"), date="2026-12-03",
                  repeats="three independent resets for every thread", window_days=90))
        template = Path(tmp)/"template.sqlite"
        os.environ["DESK_DB"] = str(template)
        command.upgrade(Config(str(ROOT/"alembic.ini")), "head")
        for path in sorted((folder/"threads").glob("*.json")):
            thread = read(path)
            for attempt in range(1,4):
                dbpath = Path(tmp)/f"{path.stem}-{attempt}.sqlite"
                shutil.copyfile(template, dbpath)
                os.environ["DESK_DB"] = str(dbpath)
                engine = engine_for_demo()
                def connection():
                    with engine.begin() as db:
                        yield db
                api.app.dependency_overrides[api.connection] = connection
                try:
                    # Provision a real account-scoped session for this reset.
                    with engine.begin() as db:
                        db.exec_driver_sql("INSERT INTO workspace VALUES (?,?)",(WORKSPACE, OPERATOR))
                        db.exec_driver_sql("INSERT INTO customer VALUES (?,?)",(WORKSPACE, thread["account"]))
                        db.exec_driver_sql("INSERT INTO session VALUES (?,?,?,?)",
                                           (WORKSPACE,thread["account"],api.digest("evaluation"),int(time.time())+3600))
                    with TestClient(api.app) as client:
                        client.cookies.set("desk_session","evaluation")
                        steps = []
                        error = None
                        try:
                            replay(client, engine, thread, records, steps)
                        except Exception as exc:
                            error = type(exc).__name__
                    emit(dict(thread=path.stem, attempt=attempt, steps=steps, error=error))
                finally:
                    api.app.dependency_overrides.pop(api.connection)
                    engine.dispose()


if __name__ == "__main__":
    main()
