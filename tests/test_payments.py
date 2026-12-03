"""Phase 6 development fixtures through the ordinary clerk and finance routes."""
import json
import sqlite3
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

import pytest
from sqlalchemy.exc import IntegrityError

from desk.adapters import Export
from desk.db import engine_for_demo
from desk.intake import save_export
from desk.proposals import Decision, decide
from desk.seed import ACCOUNT, OPERATOR, WORKSPACE
from test_delivery import Branch, token
from test_intake import desk, export


class Payment(Branch):
    def __init__(self, call, fixture="D07", second=False):
        self.call = call
        self.case_id = self.open(fixture) if not second else call("/inbox/events", dict(
            message_id="repeat-wire", sender="customer", text="Please check that wire again."))["case_id"]
        self.path = "/cases/" + self.case_id
        if not second:
            self.import_row(export("invoice", fixture))
            self.import_row(export("transfer", fixture))
            if fixture != "D09":
                self.import_row(export("remittance", fixture))
        case = self.case()
        msg = case["messages"][0]
        response = call(self.path+"/issues", dict(expected_revision=case["facts_revision"],
            request_key=self.case_id, message=msg["id"], claims=[dict(category="payment", invoice="INV-"+fixture,
            span=msg["body"], reference="BANK-"+fixture+"-wire")]), method="PUT")
        self.issue = response["issues"][0]["id"]

    def finding(self):
        return self.case()["payment_findings"][-1]


def financial_state(path):
    with sqlite3.connect(path) as db:
        return tuple(db.execute("SELECT * FROM " + table + " ORDER BY 1,2,3").fetchall()
                     for table in ("payment_allocation", "payment_ledger", "payment_balance", "action_receipt"))


def test_full_match_replay_and_restart(desk):
    call, path = desk
    p = Payment(call)
    preview = p.preview()
    assert preview["preview"]["effect"]["amount_sen"] == 120000
    # Each boot runs the ordinary HTTP endpoints against the same durable database.
    # The first approving process has exited before the replaying process starts.
    script = """import asyncio, json, sys
from httpx import ASGITransport, AsyncClient
from desk.api import app
p, payload = json.loads(sys.stdin.read())
async def approve():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://desk.test") as client:
        (await client.post("/session")).raise_for_status()
        result = await client.post("/proposals/"+p+"/decisions", json=payload)
        result.raise_for_status()
        print(json.dumps(result.json()))
asyncio.run(approve())
"""
    def boot():
        payload = dict(**token(preview), request_key="decision", decision="approve")
        result = subprocess.run([sys.executable, "-c", script], text=True, capture_output=True, check=True,
                                input=json.dumps([preview["id"], payload]))
        return json.loads(result.stdout)
    receipt = boot()
    assert receipt["effect"]["balance_sen"] == 0 and receipt["effect"]["reminders"] == "stopped"
    before = financial_state(path)
    assert list(map(len, before)) == [1, 1, 1, 1]
    assert boot() == p.decision(preview) == receipt and financial_state(path) == before
    assert p.finding()["outcome"] == "Allocation posted" and p.case()["state"] == "Open"


def test_racing_two_cases(desk):
    call, path = desk
    first, second = Payment(call), Payment(call, second=True)
    assert first.case_id != second.case_id
    previews = [first.preview(), second.preview()]
    def approve(preview):
        result = first.decision(preview, key=preview["id"], status=(200, 409))
        if "detail" in result:
            assert "Preview changed" in result["detail"] or "Eligibility changed" in result["detail"]
            return "stale"
        assert result["effect"]["action"] == "allocate"
        return "posted"
    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(approve, previews)) == ["posted", "stale"]
    assert list(map(len, financial_state(path))) == [1, 1, 1, 1]
    for case in (first, second):
        assert case.finding()["reminders"] == "stopped" and case.case()["state"] == "Open"


def test_version_rejection_and_receipt_failure_roll_back(desk):
    call, path = desk
    p = Payment(call)
    first = p.preview()
    current = call("/proposals/"+first["id"], dict(**token(first), wording="courteous"), method="PATCH")
    before = financial_state(path)
    p.decision(first, status=409)
    assert financial_state(path) == before
    engine = engine_for_demo()
    with pytest.raises(IntegrityError, match="receipt unavailable"):
        with engine.begin() as db:
            db.exec_driver_sql("""CREATE TEMP TRIGGER unavailable BEFORE INSERT ON action_receipt
                BEGIN SELECT RAISE(ABORT,'receipt unavailable'); END""")
            decide(db, (WORKSPACE, ACCOUNT), current["id"],
                   Decision(**token(current), request_key="interrupted", decision="approve"), OPERATOR)
    engine.dispose()
    assert financial_state(path) == before
    receipt = p.decision(current, choice="reject")
    assert receipt["effect"] is None and financial_state(path)[:3] == before[:3]


def test_posted_precedence_mirror_and_reversal(desk):
    call, path = desk
    p = Payment(call, "D08")
    fields = dict(invoice="INV-D08", transfer_id="D08-wire", origin_action="applied", applied_sen=70000)
    p.import_row(export("allocation", "D07", source_id="prior", **fields))
    p.import_row({**export("allocation", "D07", source_id="mirror", **fields), "adapter":"ledger_entry"})
    for kind in ("transfer", "remittance"):
        p.import_row(export(kind, "D08", index=1))
    f = p.finding()
    assert f["outcome"] == "Already posted" and f["balance_sen"] == 50000 and f["reminders"] == "active"
    assert call(p.path+"/sources/prior@1")["kind"] == "allocation"
    p.decision(p.preview())
    assert p.finding()["state"] == "Resolved" and p.case()["state"] == "Open"
    p.import_row(export("allocation", "D07", source_id="undo", **{**fields, "origin_action":"undo"},
                        entry_type="reversal", reversal_ref="applied"))
    f = p.finding()
    assert f["balance_sen"] == 120000 and f["transfers"]["D08-wire"]["available_sen"] == 120000
    assert f["outcome"] == "Competing transfers" and not financial_state(path)[1]


@pytest.mark.parametrize("change", ["second", "funds", "balance"])
def test_stale_or_changed_under_lock(desk, change):
    call, path = desk
    p = Payment(call, "D08")
    preview = p.preview()
    if change == "second":
        for kind in ("transfer", "remittance"):
            p.import_row(export(kind, "D08", index=1))
        assert p.finding()["outcome"] == "Competing transfers"
    else:
        # Simulate a source writer changing financial facts independently of the complaint revision.
        engine = engine_for_demo()
        with engine.begin() as db:
            row = (export("invoice", "D08", version=2, billed_boxes=75) if change == "balance" else
                   export("allocation", "D07", source_id="other-application", invoice="INV-other",
                          transfer_id="D08-wire", applied_sen=60000))
            save_export(db, (WORKSPACE, ACCOUNT), Export(**row))
        engine.dispose()
        assert p.case()["facts_revision"] == preview["preview"]["facts_revision"]
    before = financial_state(path)
    p.decision(preview, status=409)
    assert financial_state(path) == before


def test_partial_and_pending_credit(desk):
    call, path = desk
    p = Payment(call, "D10")
    assert p.finding()["outcome"] == "Partial payment"
    p.import_row(export("approval", "D10"))
    f = p.finding()
    assert (f["balance_sen"], f["available_sen"], f["pending_credits"]) == (120000, 80000, {"D10-fix":40000})
    assert f["owner"] == "billing" and f["action"] is None
    before = financial_state(path)
    call(p.path+"/proposals", dict(issue=p.issue, expected_revision=p.case()["facts_revision"]), 409)
    assert financial_state(path) == before
    p.import_row(export("billing_completion", "D10"))
    assert p.finding()["balance_sen"] == 80000 and p.preview()["preview"]["action"] == "allocate"


def test_unreferenced_and_other_account(desk):
    call, path = desk
    engine = engine_for_demo()
    with engine.begin() as db:
        db.exec_driver_sql("INSERT INTO customer VALUES (?,?)", (WORKSPACE, "AC-other"))
        for kind in ("transfer", "remittance"):
            row = export(kind, "D07", account="AC-other", invoice="INV-D09", reference="BANK-D09-wire")
            save_export(db, (WORKSPACE, "AC-other"), Export(**row))
    engine.dispose()
    p = Payment(call, "D09")
    f = p.finding()
    assert f["balance_sen"] == 120000 and f["action"] == "request" and f["owner"] == "finance"
    assert not f["transfers"] and "invoice-linked remittance" in f["reason"]
    assert all("D07" not in ref for ref in f["sources"])
    before = financial_state(path)
    req = p.preview()
    assert req["preview"]["action"] == "request"
    p.decision(req)
    assert financial_state(path)[:3] == before[:3] and p.finding()["request"] == req["id"]
    p.reply("finance", "Invoice advice attached.", [export("remittance", "D07", source_id="D09-advice",
            invoice="INV-D09", reference="BANK-D09-wire", remittance="ADV-D09-wire")], request_ref=req["id"])
    assert p.finding()["outcome"] == "Reference verified" and not p.finding().get("request")
    case = p.case()
    msg = next(m for m in case["messages"] if m["sender"] == "customer")
    call(p.path+"/issues", dict(message=msg["id"], request_key="link-advice",
         expected_revision=case["facts_revision"], claims=[dict(category="payment", span=msg["body"],
         invoice="INV-D09", reference="BANK-D09-wire")]), method="PUT")
    assert p.finding()["action"] == "allocate"
