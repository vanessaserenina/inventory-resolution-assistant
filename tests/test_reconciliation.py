"""Compound release exits through clerk intake, approval, billing and worker recovery."""
import json
import sqlite3
import subprocess
import sys

import pytest

from phase0.replay import DEV
from test_delivery import Branch, record
from test_intake import desk, export


class Compound(Branch):
    def __init__(self, call, fixture="D10", *, split=True):
        self.call, self.fixture = call, fixture
        self.case_id = self.open(fixture)
        self.path = "/cases/"+self.case_id
        for kind in ("invoice","dispatch","receipt","transfer","remittance"):
            self.import_row(export(kind,fixture))
        self.invoice = "INV-"+fixture
        self.line = "PO-"+fixture+"-1"
        self.issues = {}
        self.split(["delivery","price","payment"] if split else ["delivery"])

    def split(self, categories):
        case = self.case()
        msg = next(m for m in case["messages"] if m["sender"]=="customer")
        claims = [dict(category=c,span=msg["body"],invoice=self.invoice,**(
            dict(reference="BANK-"+self.fixture+"-wire") if c=="payment" else
            dict(line=self.line,coverage="Whole line"))) for c in categories]
        result = self.call(self.path+"/issues",dict(message=msg["id"],request_key=self.case_id+str(categories),
            expected_revision=case["facts_revision"],claims=claims),method="PUT")
        self.issues = {k:v["id"] for k,v in zip(categories,result["issues"],strict=True)}
        self.issue = self.issues["delivery"]

    def evidence(self, index):
        events = json.loads((DEV/"threads"/(self.fixture+".json")).read_text())["events"]
        event = events[index]
        kind = "agreement" if event["sender"]=="sales" else "fulfillment"
        return self.reply(event["sender"],event["text"],[export(kind,self.fixture)])

    def bundle(self,status=200,**extra):
        return self.call(self.path+"/reconciliations",dict({"issues":[self.issue,self.issues["price"]],
                         "line":self.line,"expected_revision":self.case()["facts_revision"]},**extra),status)

    def complete(self,p,parts,source="billing-memo",*,fresh_process=False,**updates):
        fields = dict(invoice=self.invoice,remedy=p["id"],external_id="memo-1",status="posted",
                      components=json.dumps(parts),total_sen=sum(c["amount_sen"] for c in parts))
        event = dict(thread_ref=self.case_id,message_id="billing-"+source,sender="billing",text=source,
                     attachments=[record("billing_completion",source,**{**fields,**updates})])
        if fresh_process:
            # The committing API exits before either the replay or the worker can open its database.
            script = """import asyncio, json, sys
from httpx import ASGITransport, AsyncClient
from desk.api import app
async def complete():
    async with AsyncClient(transport=ASGITransport(app=app),base_url='http://desk.test') as client:
        (await client.post('/session')).raise_for_status()
        result = await client.post('/inbox/events',json=json.load(sys.stdin))
        result.raise_for_status()
        print(json.dumps(result.json()))
asyncio.run(complete())
"""
            result = subprocess.run([sys.executable,"-c",script],input=json.dumps(event),text=True,
                                    capture_output=True,check=True,timeout=120)
            return json.loads(result.stdout)
        return self.call("/inbox/events",event)

    def pay(self,status=200):
        return self.call(self.path+"/proposals",dict(issue=self.issues["payment"],
                         expected_revision=self.case()["facts_revision"]),status)


def restart_worker():
    # A new process opens the committed database using the ordinary worker's recheck operation.
    subprocess.run([sys.executable,"-c","from desk.db import engine_for_demo; from desk.rechecks import drain_one; "
                    "assert drain_one(engine_for_demo())"],check=True,timeout=120)


@pytest.mark.parametrize("fixture",["D10","D11"])
def test_compound_reply_orders_and_restart(desk,fixture):
    call,path = desk
    c = Compound(call,fixture)
    case = c.case()
    assert len(case["issues"]) == 3 and c.finding()["unverified"] == 10
    assert case["payment_findings"][-1]["balance_sen"] == 120000
    assert case["payment_findings"][-1]["outcome"] == "Partial payment"
    c.evidence(1)
    c.bundle(409)
    c.evidence(2)
    c.bundle(422,amount_sen=44000)
    p = c.bundle()
    body = p["preview"]
    parts = body["effect"]["components"]
    assert [(v["reason"],v["quantity_boxes"],v["amount_sen"]) for v in parts] == [
        ("shortage",10,24000),("price",40,16000)]
    assert (body["balance_sen"],body["effect"]["amount_sen"],body["projected_balance_sen"]) == (120000,40000,80000)
    assert c.decision(p) == c.decision(p)
    with sqlite3.connect(path) as db:
        before = db.execute("SELECT revision FROM invoice WHERE id=?",(c.invoice,)).fetchone()[0]
    for reason,wrong,changes in [
        ("short",parts[:1],{}),("excess",[parts[0],dict(parts[1],amount_sen=20000)],{}),
        ("coverage",[parts[0],dict(parts[1],coverage=parts[0]["coverage"])],{}),
        ("quantity",[parts[0],dict(parts[1],quantity_boxes=50)],{}),
        ("identity",[parts[0],dict(parts[1],component_id="other")],{}),
        ("wrong-invoice",parts,dict(invoice="INV-other"))]:
        c.complete(p,wrong,reason,external_id=reason,**changes)
        with sqlite3.connect(path) as db:
            assert db.execute("SELECT count(*) FROM credit_entry").fetchone()==(0,)
            assert db.execute("SELECT count(*) FROM payment_allocation").fetchone()==(0,)
        assert c.case()["payment_findings"][-1]["balance_sen"]==120000
    receipt = c.complete(p,list(reversed(parts)),fresh_process=fixture=="D10")
    assert receipt["completion_receipts"][0]["components"]==parts
    assert c.complete(p,list(reversed(parts)))==receipt
    case = c.case()
    assert case["pending_rechecks"], (c.finding()["reason"],receipt,case["payment_findings"][-1]["reason"])
    assert case["pending_rechecks"][0]["balance_sen"]==80000
    assert c.finding()["completion"]==case["price_findings"][-1]["completion"]
    c.pay(409)
    with sqlite3.connect(path) as db:
        assert db.execute("SELECT count(*),sum(amount_sen) FROM credit_entry").fetchone()==(2,40000)
        assert db.execute("SELECT revision FROM invoice WHERE id=?",(c.invoice,)).fetchone()==(before+1,)
        assert db.execute("SELECT count(*) FROM delivery_completion").fetchone()==(1,)
    restart_worker()
    assert c.case()["pending_rechecks"]==[]
    fresh = c.pay()
    assert fresh["preview"]["effect"]["amount_sen"]==80000
    allocation = c.decision(fresh,"allocate")
    assert c.decision(fresh,"allocate")==allocation
    assert allocation["effect"]["balance_sen"]==0 and allocation["effect"]["reminders"]=="stopped"
    assert c.case()["state"]=="Open"
    with sqlite3.connect(path) as db:
        assert db.execute("SELECT count(*) FROM payment_allocation").fetchone()==(1,)
        assert db.execute("SELECT count(*) FROM payment_ledger").fetchone()==(1,)


def test_changed_evidence_holds_both_components(desk):
    call,path = desk
    c = Compound(call,split=False)
    c.evidence(1)
    standalone = c.preview()
    c.split(["delivery","price","payment"])
    c.decision(standalone,status=409)
    c.evidence(2)
    p = c.bundle()
    staged = c.decision(p)
    c.reply("sales","Corrected accepted rate.",[export("agreement","D10",version=2,unit_sen=2100)])
    c.complete(p,p["preview"]["effect"]["components"])
    for key in ("delivery_findings","price_findings"):
        f = c.case()[key][-1]
        assert f["state"]=="Needs review" and f["prior_receipt"]==staged["id"]
    c.bundle(409)
    with sqlite3.connect(path) as db:
        assert db.execute("SELECT state FROM remedy").fetchall()==[("held",)]
        assert db.execute("SELECT count(*) FROM credit_entry").fetchone()==(0,)


def test_shared_reservation_and_disappearing_funds(desk):
    call,path = desk
    c = Compound(call)
    c.evidence(1)
    c.evidence(2)
    other = Compound.__new__(Compound)
    other.call,other.fixture,other.invoice,other.line = call,c.fixture,c.invoice,c.line
    other.case_id = call("/inbox/events",dict(message_id="second",sender="customer",
        text="Check the delivery, price and wire again for INV-D10."))["case_id"]
    other.path = "/cases/"+other.case_id
    other.split(["delivery","price","payment"])
    first, second = c.bundle(),other.bundle()
    c.decision(first)
    other.decision(second,key="second",status=409)
    c.complete(first,first["preview"]["effect"]["components"])
    restart_worker()
    stale = other.pay()
    c.import_row(export("allocation","D10",source_id="used-elsewhere",invoice="INV-other",origin_action="other"))
    c.import_row(export("remittance","D10",version=2))
    pending = other.case()["pending_rechecks"]
    assert len(pending)==1
    restart_worker()
    other.decision(stale,key="stale",status=409)
    f = other.case()["payment_findings"][-1]
    assert f["owner"]=="finance" and f["action"] is None and f["balance_sen"]==80000
    assert "available funds" in f["reason"]
    with sqlite3.connect(path) as db:
        assert db.execute("SELECT count(*) FROM remedy").fetchone()==(1,)
        assert db.execute("SELECT count(*) FROM credit_entry").fetchone()==(2,)
        assert db.execute("SELECT count(*) FROM payment_allocation").fetchone()==(0,)


@pytest.mark.parametrize("condition",["replacement","prior posting","tier","equal price"])
def test_compound_eligibility_boundaries(desk,condition):
    call,path = desk
    c = Compound(call)
    c.evidence(1)
    c.evidence(2)
    if condition == "prior posting":
        c.import_row(export("billing_completion","D10"))
        f = c.finding()
        assert f["original_receipt"]["source"]=="billing_completion-D10-credit@1"
        assert f["original_receipt"]["id"]=="D10-credit"
    elif condition == "replacement":
        c.import_row(record("replacement_authorization","replace",order="PO-D10",coverage="D10-tail",
                            quantity_boxes=10,unit="box",approved="yes"))
        assert c.finding()["original_receipt"]["source"]=="replace@1"
    elif condition == "tier":
        c.import_row(export("agreement","D10",version=2,min_boxes=45))
        assert "tier" in c.finding()["reason"]
    else:
        c.import_row(export("agreement","D10",version=2,unit_sen=2400))
        p = c.bundle()
        c.decision(p)
        c.complete(p,p["preview"]["effect"]["components"])
        with sqlite3.connect(path) as db:
            assert db.execute("SELECT amount_sen FROM credit_entry ORDER BY amount_sen").fetchall()==[(0,),(24000,)]
        return
    c.bundle(409)
    assert c.finding()["owner"]=="AR clerk"
    with sqlite3.connect(path) as db:
        assert db.execute("SELECT count(*) FROM credit_entry").fetchone()==(0,)
