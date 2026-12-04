"""Phase 9 regression checks use development data and disposable copies."""
import csv
import json
import sqlite3

import pytest
from fastapi.testclient import TestClient

from desk import api
from desk.db import engine_for_demo
from phase0.replay import DEV, catalog, read
from phase9 import score
from phase9.run import replay
from test_intake import desk


def test_review_binding_and_failed_attempt(tmp_path, monkeypatch):
    keys = tmp_path/"evaluator/key"
    keys.mkdir(parents=True)
    key = read(DEV/"expectations/D07.json")
    (keys/"D07.json").write_text(json.dumps(key))
    monkeypatch.setattr(score,"BENCH",tmp_path)
    trace = tmp_path/"trace"
    reviews = tmp_path/"review.csv"
    step = dict(status="completed",event=1,decision={"operation":"inspect_payment","claims":[]},
                imports=[],shortlist={"candidates":[]},error=None)
    rows = [dict(suite="benchmark",variant="fixed")]+[
        dict(thread="D07",attempt=n,steps=[step],error=None) for n in (1,2,3)]

    def write_trace():
        trace.write_text("\n".join(map(json.dumps,rows)))

    def grade(variant="fixed",credit=1):
        row = dict(thread="D07",first_correct=credit,whole_sequence=0,avoidable=0,
                   variant=variant,trace_sha256=score.trace_digest(trace),attempt=1,event=1)
        with reviews.open("w",newline="") as stream:
            writer=csv.DictWriter(stream,fieldnames=row)
            writer.writeheader()
            writer.writerow(row)

    write_trace()
    grade()
    assert score.summarize(trace,reviews,None)["correct"]==1
    grade("openai")
    with pytest.raises(ValueError,match="does not match"):
        score.summarize(trace,reviews,None)
    grade()
    rows[1].update(steps=[],error="TimeoutError")
    write_trace()
    with pytest.raises(ValueError,match="does not match"):
        score.summarize(trace,reviews,None)
    grade()
    with pytest.raises(ValueError,match="Positive credit"):
        score.summarize(trace,reviews,None)
    grade(credit=0)
    result = score.summarize(trace,reviews,None)
    assert (result["attempted"],result["correct"])==(1,0)


def test_clerk_replay_keeps_posting_and_interventions_separate(desk, monkeypatch):
    _, dbpath = desk
    monkeypatch.setenv("DESK_ROUTER","fixed")
    thread = read(DEV/"threads/D07.json")
    rows = catalog(DEV)
    engine = engine_for_demo()
    try:
        with engine.begin() as db:
            db.exec_driver_sql("INSERT INTO customer VALUES (?,?)",(api.WORKSPACE,thread["account"]))
        monkeypatch.setattr(api,"ACCOUNT",thread["account"])
        with TestClient(api.app) as client:
            client.post("/session").raise_for_status()
            steps=[]
            replay(client,engine,thread,rows,steps,["payment"])
        first,reply=steps
        assert first["unassisted"]["issues"]==[]
        assert first["after_clerk"]["findings"][0]["action"]=="allocate"
        assert reply["unassisted"]["findings"][0]["posted_actions"]==["D07-alloc"]
        final=reply["after_clerk"]
        assert final["findings"][0]["balance_sen"]==0 and final["findings"][0]["reminders"]=="stopped"
        assert final["receipts"] and final["state"]=="Open" and not final["closure"]
        with sqlite3.connect(dbpath) as db:
            assert db.execute("SELECT count(*) FROM payment_allocation").fetchone()[0]==0
    finally:
        engine.dispose()
