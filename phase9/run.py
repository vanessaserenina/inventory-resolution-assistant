"""Replay blind prefixes, then exercise the scripted clerk trajectory."""
import argparse
import asyncio
import csv
import io
import json
import os
import platform
import shutil
import sqlite3
import tempfile
import time
from pathlib import Path
from importlib.metadata import version

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient

from desk import api, runs
from desk.rechecks import drain_one
from phase9.clerk import checkpoint, clerk_step
from phase9.provenance import manifest_path, run_config, trace_digest, write_browser_manifest
from desk.db import ROOT, engine_for_demo
from desk.seed import OPERATOR, WORKSPACE
from desk.routing import smoke
from phase0.replay import BENCH, DEV, RUNNER, catalog, digest, read, snapshot


def replay(client, engine, thread, records, steps, categories, observe=None):
    for index, event in enumerate(thread["events"], 1):
        arrival = time.perf_counter()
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
        if index == 1:
            arrival = started
        payload = {k:event[k] for k in ("message_id", "sender", "text")}
        response = client.post("/inbox/events", json=dict(**payload, thread_ref=thread["thread_id"],
                                                          message_date="2026-12-03"))
        response.raise_for_status()
        receipt = response.json()
        while drain_one(engine):
            pass
        asyncio.run(runs.process(engine, "phase9"))
        path = "/cases/" + receipt["case_id"]
        response = client.get(path)
        response.raise_for_status()
        view = response.json()
        run = next(r for r in view["runs"] if r["message"] == receipt["receipt_id"])
        steps.append(dict(unassisted=checkpoint(view), event=index, imports=imports, api_ms=round(1000*(time.perf_counter()-started), 2),
                          status=run["status"], error=run["error"], shortlist=run["shortlist"],
                          decision=run["result"], trace={k:v for k,v in run["trace"].items() if k!="response_id"},
                          state=view["state"],
                          issues=view["issues"], receipts=len(view["decisions"])))
        step = steps[-1]
        if observe:
            step["browser"] = observe(receipt, run, arrival)
        step["interventions"] = []
        after = clerk_step(client, path, view, event, visible, categories, step["interventions"], run["result"])
        while drain_one(engine):
            after = client.get(path).json()
        step["after_clerk"] = checkpoint(after)
        with engine.connect() as db:
            scope = (view["workspace"], view["account"])
            for table in ("payment_balance", "payment_allocation", "payment_ledger", "credit_entry"):
                rows = db.exec_driver_sql("SELECT * FROM "+table+" WHERE w=? AND a=?",scope).mappings()
                step["after_clerk"][table] = [dict(row) for row in rows]



def hosted_preflight():
    # A returned but invalid routing decision verifies transport. Keep that
    # failure visible and apply normal validation to every benchmark response.
    try:
        asyncio.run(smoke())
    except ValueError as exc:
        return {"provider_reached": True, "validation_error": str(exc)}
    return {"provider_reached": True, "validation_error": None}


def reference_categories(folder, thread_id):
    # Evaluator-only: the driver uses these labels AFTER recording the blind result.
    keys = DEV/"expectations" if folder==DEV else BENCH/"evaluator/key"
    category = read(keys/(thread_id+".json"))["category"]
    if category=="compound":
        return ["delivery","price","payment"]
    return ["price" if category=="pricing" else category]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("suite", choices=("development","benchmark"))
    parser.add_argument("variant", choices=("fixed","openai"))
    parser.add_argument("output", type=Path)
    parser.add_argument("--browser", type=Path, help="Capture Chrome on the actual first attempt and export its timings")
    args = parser.parse_args()
    if args.browser and (args.browser.exists() or manifest_path(args.browser).exists() or args.browser == args.output):
        parser.error("Choose new, distinct trace and browser artifact paths")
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
    config = run_config(args.suite, args.variant, base/"manifest.json")
    observations = []
    with args.output.open("x", encoding="utf8", newline="\n") as output, tempfile.TemporaryDirectory() as tmp:
        def emit(obj):
            output.write(json.dumps(obj, separators=(",",":"))+"\n")
            output.flush()
        emit(dict(**config, preflight=preflight,
                  python=platform.python_version(), packages={p:version(p) for p in ("fastapi","sqlalchemy","openai")},
                  sqlite=sqlite3.sqlite_version, runner_sha256=digest(Path(__file__)),
                  date="2026-12-03", repeats="three independent resets for every thread"))
        template = Path(tmp)/"template.sqlite"
        os.environ["DESK_DB"] = str(template)
        command.upgrade(Config(str(ROOT/"alembic.ini")), "head")
        for path in sorted((folder/"threads").glob("*.json")):
            thread = read(path)
            for attempt in range(1,4):
                dbpath = Path(tmp)/f"{path.stem}-{attempt}.sqlite"
                shutil.copyfile(template, dbpath)
                if attempt == 1 and args.browser:
                    from phase9.latency import observed_replay, browser_events
                    steps = []
                    error = None
                    try:
                        observed_replay(thread, records, dbpath, reference_categories(folder,path.stem), steps)
                    except Exception as exc:
                        error = type(exc).__name__
                    events = browser_events(thread, steps)
                    observations.append(dict(thread=path.stem, variant=args.variant, **events[0], events=events))
                    emit(dict(thread=path.stem, attempt=attempt, steps=steps, error=error))
                    continue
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
                            replay(client, engine, thread, records, steps, reference_categories(folder,path.stem))
                        except Exception as exc:
                            error = type(exc).__name__
                    emit(dict(thread=path.stem, attempt=attempt, steps=steps, error=error))
                finally:
                    api.app.dependency_overrides.pop(api.connection)
                    engine.dispose()
    if args.browser:
        with args.browser.open("x", encoding="utf8", newline="\n") as browser:
            for row in observations:
                browser.write(json.dumps(row)+"\n")
        write_browser_manifest(args.browser, trace_digest(args.output), config)


if __name__ == "__main__":
    main()
