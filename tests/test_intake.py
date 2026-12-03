"""Phase 2 exit checks through the ordinary HTTP routes, with an empty source store."""
import csv
import io
import json
import socket
import sqlite3
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from http.cookiejar import CookieJar
from urllib.error import HTTPError
from urllib.request import HTTPCookieProcessor, Request, build_opener

import pytest
import uvicorn
from alembic import command
from alembic.config import Config

from desk.api import app, connection
from desk.adapters import Export, REGISTRY, parse
from desk.db import ROOT, engine_for_demo
from desk.seed import WORKSPACE, ACCOUNT, OPERATOR
from phase0.replay import DEV


@pytest.fixture
def desk(tmp_path, monkeypatch):
    path = tmp_path / "intake.sqlite"
    monkeypatch.setenv("DESK_DB", str(path))
    command.upgrade(Config(str(ROOT/"alembic.ini")), "head")
    engine = engine_for_demo()
    with engine.begin() as db:
        db.exec_driver_sql("INSERT INTO workspace VALUES (?,?)", (WORKSPACE, OPERATOR))
        db.exec_driver_sql("INSERT INTO customer VALUES (?,?)", (WORKSPACE, ACCOUNT))

    def test_connection():
        with engine.begin() as db:
            yield db

    app.dependency_overrides[connection] = test_connection
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        url = f"http://127.0.0.1:{sock.getsockname()[1]}"
        server = uvicorn.Server(uvicorn.Config(app, log_level="error", access_log=False))
        thread = threading.Thread(target=server.run, kwargs={"sockets":[sock]}, daemon=True)
        thread.start()
        try:
            deadline = time.monotonic() + 10
            while not server.started:
                assert thread.is_alive() and time.monotonic() < deadline
                time.sleep(.02)
            client = build_opener(HTTPCookieProcessor(CookieJar()))

            def call(route, data=None, status=200, method=None):
                req = Request(url+route, data=None if data is None else json.dumps(data).encode(),
                              headers={"Content-Type":"application/json"}, method=method)
                try:
                    response = client.open(req, timeout=5)
                except HTTPError as exc:
                    response = exc
                with response:
                    body = json.load(response)
                    expected = (status,) if isinstance(status, int) else status
                    assert response.status in expected, (response.status, body)
                    return body

            call("/session", {})
            yield call, path
        finally:
            server.should_exit = True
            thread.join(8)
            app.dependency_overrides.pop(connection)
            engine.dispose()


def export(kind, case="D01", index=0, **changes):
    with (DEV/"exports"/(kind+".csv")).open(newline="", encoding="utf8") as stream:
        records = [r for r in csv.DictReader(stream) if r["account"] == "AC-"+case]
    fields = {**records[index], "account":ACCOUNT, **changes}
    buf = io.StringIO(newline="")
    writer = csv.DictWriter(buf, fieldnames=fields)
    writer.writeheader()
    writer.writerow(fields)
    return {"adapter":kind,"filename":kind+".csv","content":buf.getvalue()}


def test_phase2_exit_and_source_history(desk):
    call, path = desk
    initial = json.loads((DEV/"threads/D01.json").read_text())["events"][0]
    event = dict(thread_ref="D01", request_ref="WH-1", message_id=initial["message_id"],
                 text=initial["text"], sender=initial["sender"])
    parent = call("/inbox/events",event)
    case = "/cases/"+parent["case_id"]
    def submit(data, **overrides):
        return call("/imports",{**data, "case_id":parent["case_id"], **overrides})

    bill = export("invoice")
    dispatch = export("dispatch")
    receipt = export("receipt")
    # Last invalid row leaves neither first row, candidate, nor receipt.
    broken = bill["content"] + bill["content"].splitlines(keepends=True)[1].replace(",50,",",2.5,")
    call("/imports",{**bill,"content":broken},422)
    assert call(case)["sources"] == []
    with sqlite3.connect(path) as db:
        assert db.execute("SELECT COUNT(*) FROM source_version").fetchone()[0] == 0
        assert db.execute("SELECT COUNT(*) FROM import_receipt").fetchone()[0] == 0

    assert submit(bill)["accepted_rows"] == 1
    # Deliberately import the signed slip before the independent dispatch.
    submit(receipt)
    assert call(case)["signed_totals"] == []
    assert any(s["status"] == "pending" for s in call(case)["sources"])
    submit(dispatch)
    opened = call(case)
    assert [(f["label"],f["boxes"]) for f in opened["findings"]] == [
        ("Dispatched",50), ("Billed",50), ("Signed receipt",40)]
    assert opened["signed_totals"][0]["boxes"] == 40
    assert submit(receipt, filename="other-name.csv")["new_versions"] == 0
    assert call(case)["facts_revision"] == opened["facts_revision"]
    second_id = export("receipt",source_id="independent-copy")
    submit(second_id)
    assert call(case)["signed_totals"][0]["boxes"] == 40
    submit(export("receipt",source_id="independent-copy",version="2",accepted_boxes="41",shipment="unconfirmed"))
    assert call(case)["signed_totals"][0]["boxes"] == 0
    assert any(f["label"] == "Conflicting receiving event" for f in call(case)["findings"])
    submit(export("receipt",source_id="independent-copy",version="3"))
    assert call(case)["signed_totals"][0]["boxes"] == 40
    proof = call(case+"/sources/receipt-D01-signed@1")
    assert proof["raw_header"]+proof["raw_row"] == receipt["content"]
    assert (proof["row_number"],proof["role"],proof["parsed_fields"]["accepted_boxes"]) == (2,"receiving",40)
    assert proof["importer"] and proof["received"]

    # Invalid and wrong-role attachments preserve the correspondence and cannot become evidence.
    bad = dict(message_id="R1", request_ref="WH-1", sender="customer", text="I am receiving. Signed for 50!",
               attachments=[{"adapter":"receipt","filename":"bad.csv","content":"broken"}, receipt])
    accepted = call("/inbox/events",bad)
    assert accepted["case_id"] == parent["case_id"]
    assert [a["status"] for a in accepted["attachments"]] == ["rejected","rejected"]
    view = call(case)
    assert view["messages"][-1]["body"] == bad["text"]
    assert all(a["reason"] for a in view["messages"][-1]["attachments"])
    assert view["signed_totals"][0]["boxes"] == 40
    assert call("/inbox/events",bad) == accepted
    call("/inbox/events",{**bad,"text":"changed"},409)
    assert call(case)["facts_revision"] == view["facts_revision"]
    call("/cases/foreign/links",{"invoice":"INV-D01","line":"PO-D01-1","expected_revision":1},404)
    call("/imports",{**bill,"content":bill["content"].replace(ACCOUNT,"AC-other")},422)

    conflict = export("receipt",accepted_boxes="39")
    first = export("receipt",source_id="must-rollback")
    mixed = {**first,"content":first["content"]+conflict["content"].splitlines(keepends=True)[1]}
    quarantine = call("/imports",{**mixed,"case_id":parent["case_id"]},409)
    assert quarantine["status"] == "quarantined" and quarantine["accepted_rows"] == 0
    with sqlite3.connect(path) as db:
        assert db.execute("SELECT COUNT(*) FROM source_version WHERE id='must-rollback'").fetchone()[0] == 0
        assert db.execute("SELECT content FROM import_receipt WHERE id=?", (quarantine["receipt_id"],)).fetchone()[0] == mixed["content"]
        assert db.execute("SELECT id FROM shipment").fetchone()[0] == "LOAD-D01"

    next_slip = export("receipt",index=1)
    reply = dict(message_id="D01-M2",thread_ref="D01",sender="receiving",text="Second signature",
                 attachments=[next_slip,{**receipt,"content":"invalid csv"},conflict])
    with ThreadPoolExecutor(2) as pool:
        replay = list(pool.map(lambda _: call("/inbox/events",reply),range(2)))
    assert replay[0] == replay[1]
    assert [x["status"] for x in replay[0]["attachments"]] == ["accepted","rejected","quarantined"]
    assert call(case)["signed_totals"][0]["boxes"] == 50
    submit(export("receipt",index=1,version="2",accepted_boxes="8"))
    assert call(case)["signed_totals"][0]["boxes"] == 48
    assert call(case+"/sources/receipt-D01-last@1")["current"] is False
    assert call(case+"/sources/receipt-D01-last@2")["current"] is True
    history = call(case)["history"]
    assert any(sum(f["boxes"] for f in h["details"]["findings"] if f["label"]=="Signed receipt") == 50 for h in history)
    with sqlite3.connect(path) as db:
        assert not db.execute("PRAGMA foreign_key_check").fetchall()


def test_ambiguous_link_and_clerk_scope(desk):
    call, _ = desk
    # The two D02 order candidates are presented in the designated session account.
    for index in (0, 1):
        call("/imports", export("invoice","D02",index))
    remittance = export("remittance","D07",invoice="")
    event = dict(message_id="ambiguous-advice",thread_ref="two-orders",sender="finance",
                 text="Please match our advice.",attachments=[remittance])
    result = call("/inbox/events",event)
    case = "/cases/"+result["case_id"]
    assert result["attachments"][0]["status"] == "pending"
    view = call(case)
    assert len(view["candidate_lines"]) == 2 and not any(c["selected"] for c in view["candidate_lines"])
    src = view["sources"][0]
    assert src["status"] == "pending"
    choice = dict(expected_revision=view["facts_revision"],invoice="INV-D02B",line="PO-D02-1B",source_ref=src["ref"])
    call(case+"/links",{**choice,"invoice":"INV-D03"},404)
    call(case+"/links",{**choice,"expected_revision":choice["expected_revision"]+1},409)
    call(case+"/links",choice)
    after = call(case)
    assert after["messages"][0]["attachments"][0]["status"] == "accepted"
    linked = next(s for s in after["sources"] if s["ref"] == src["ref"])
    assert (linked["invoice"],linked["line"],linked["role"]) == ("INV-D02B","PO-D02-1B","finance")
    assert call("/inbox/events",event) == result  # original pending receipt survives the choice
    assert after["history"][-1]["kind"] == "line_confirmed"


def test_development_contracts():
    for path in (DEV/"exports").glob("*.csv"):
        with path.open(encoding="utf8",newline="") as stream:
            for row in csv.DictReader(stream):
                buf = io.StringIO()
                writer = csv.DictWriter(buf,fieldnames=row)
                writer.writeheader()
                writer.writerow(row)
                payload = Export(adapter=path.stem,filename=path.name,content=buf.getvalue())
                parsed = parse(payload,(row["workspace"],row["account"]),REGISTRY[path.stem][0])
                assert parsed[0][0] == row


def test_extended_registered_sources(desk):
    call, _ = desk
    approval = dict(source_id="replace-auth", version="1", workspace=WORKSPACE, account=ACCOUNT,
                    order="PO-D01", coverage="tail", quantity_boxes="10", unit="box", approved="yes")
    complete = dict(source_id="replace-done", version="1", workspace=WORKSPACE, account=ACCOUNT,
                    invoice="INV-D01", remedy="replacement", status="completed", shipment="LOAD-D01",
                    line="PO-D01-1", receipt_id="slip", receiving_event="restock", unit="box",
                    signed="yes", accepted_boxes="10")
    extensions = []
    for adapter, fields in (("replacement_authorization",approval),("replacement_completion",complete)):
        buf = io.StringIO()
        writer = csv.DictWriter(buf,fieldnames=fields)
        writer.writeheader()
        writer.writerow(fields)
        extensions.append(dict(adapter=adapter,filename="warehouse.csv",content=buf.getvalue()))
    extensions.extend([
        {**export("agreement","D04",supersedes_id="prior"),"adapter":"amendment"},
        {**export("allocation","D07"),"adapter":"ledger_entry"},
        export("fulfillment","D10"),export("billing_completion","D10"),export("transfer","D09")
    ])
    for item in extensions:
        assert call("/imports",item)["accepted_rows"] == 1
