"""Phase 4 exit checks use independent development prefixes through the public API."""
import csv
import io
import json
import sqlite3
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

import pytest

from desk.seed import ACCOUNT, WORKSPACE
from desk.db import engine_for_demo
from desk.proposals import Decision, decide
from sqlalchemy.exc import IntegrityError
from phase0.replay import DEV
from test_intake import desk, export


def record(kind, source_id, **fields):
    row = dict(source_id=source_id,version=1,workspace=WORKSPACE,account=ACCOUNT) | fields
    buf = io.StringIO(newline="")
    writer = csv.DictWriter(buf,fieldnames=row)
    writer.writeheader()
    writer.writerow(row)
    return dict(adapter=kind,filename=kind+".csv",content=buf.getvalue())


class Branch:
    def __init__(self, call, fixture="D01"):
        self.call = call
        self.case_id = self.open(fixture)
        self.path = "/cases/"+self.case_id
        for kind in ("invoice","dispatch","receipt"):
            self.import_row(export(kind,fixture))
        self.confirm(fixture)
        self.issue = self.finding()["issue"]

    def open(self,fixture):
        first = json.loads((DEV/"threads"/(fixture+".json")).read_text())["events"][0]
        receipt = self.call("/inbox/events",dict(message_id=first["message_id"],thread_ref=fixture,
                          sender=first["sender"],text=first["text"]))
        return receipt["case_id"]

    def confirm(self,fixture,coverage=None):
        case = self.case()
        message = case["messages"][0]
        self.call(self.path+"/issues",dict(expected_revision=case["facts_revision"],request_key=self.case_id,
                  message=message["id"],claims=[dict(category="delivery",span=message["body"],
                  invoice="INV-"+fixture,line="PO-"+fixture+"-1",coverage=coverage or "LOAD-"+fixture)]),method="PUT")

    def import_row(self,row):
        return self.call("/imports",{**row,"case_id":self.case_id})

    def case(self):
        return self.call(self.path)

    def finding(self):
        return self.case()["delivery_findings"][-1]

    def preview(self):
        return self.call(self.path+"/proposals",dict(issue=self.issue,expected_revision=self.case()["facts_revision"]))

    def reply(self,sender,text,attachments=(),**kwargs):
        return self.call("/inbox/events",dict(thread_ref=self.case_id,message_id=sender+"-"+text,sender=sender,
                         text=text,attachments=list(attachments),**kwargs))

    def decision(self,p,key="decision",choice="approve",status=200):
        return self.call("/proposals/"+p["id"]+"/decisions",
                         dict(**token(p),request_key=key,decision=choice),status)

    def final_shortage(self):
        return self.reply("warehouse","Final disposition attached.",[export("fulfillment","D10",shipment="LOAD-D01",
                          line="PO-D01-1",coverage="D01-tail")])


def token(p):
    return dict(version=p["version"],digest=p["digest"],expected_revision=p["preview"]["facts_revision"])


def test_imported_shortage_credit_carries_receipt_into_customer_update(desk):
    call, dbpath = desk
    branch = Branch(call, "D10")
    for kind in ("fulfillment", "approval", "billing_completion"):
        branch.import_row(export(kind, "D10"))
    branch.reply("customer", "Please confirm the credit has posted.")
    preview = branch.preview()
    assert preview["preview"]["action"] == "explanation"
    assert "D10-credit" in preview["preview"]["text"] and preview["preview"]["balance_sen"] == 80000
    branch.decision(preview)
    view = branch.case()
    final = call(branch.path+"/updates", dict(kind="final",expected_revision=view["facts_revision"]))
    assert "D10-credit" in final["preview"]["text"] and "RM800.00" in final["preview"]["text"]
    with sqlite3.connect(dbpath) as db:
        assert not db.execute("SELECT 1 FROM remedy UNION ALL SELECT 1 FROM credit_entry").fetchall()


def billing(p,source="billing-final",**changes):
    effect = p["preview"]["effect"]
    fields = dict(invoice="INV-D01",remedy=p["id"],external_id="posted-1",status="posted",
                  components=json.dumps([effect["component"]]),total_sen=effect["amount_sen"])
    return record("billing_completion",source,**{**fields,**changes})


def test_duplicate_later_receipt_history_and_challenge(desk):
    call,path = desk
    b = Branch(call)
    first = b.finding()
    assert (first["billed"],first["signed"],first["unverified"],first["owner"]) == (50,40,10,"warehouse")
    p = b.preview()
    assert "LOAD-D01" in p["preview"]["text"] and "10 boxes" in p["preview"]["text"]
    request = b.decision(p)
    b.import_row({**export("receipt",source_id="duplicate-slip"),"filename":"rescan.csv"})
    assert b.finding()["signed"] == 40 and b.finding()["request"] == p["id"]
    b.reply("receiving","Second signed receiving event.",[export("receipt",index=1)],request_ref=p["id"])
    assert b.finding()["signed"] == 50 and b.finding()["action"] == "explanation"
    assert call(b.path+"/sources/"+first["sources"][-1])["body"]["accepted_boxes"] == "40"
    assert b.case()["delivery_findings"][0] == first
    explanation = b.preview()
    b.decision(explanation,"accept-proof")
    assert b.finding()["state"] == "Resolved" and b.case()["state"] == "Open"
    b.reply("customer","We dispute the signature on the receipt.")
    assert b.finding()["state"] == "Needs review" and b.finding()["action"] is None
    assert b.decision(p) == request
    with sqlite3.connect(path) as db:
        assert db.execute("SELECT open FROM requirement").fetchall() == [(0,)]
        assert db.execute("SELECT count(*) FROM credit_entry").fetchone() == (0,)


def test_credit_atomic_approval_completion_and_replay(desk):
    call,path = desk
    b = Branch(call)
    stale = b.preview()
    b.final_shortage()
    b.decision(stale,"stale",status=409)
    p = b.preview()
    assert p["preview"]["effect"]["amount_sen"] == 20000
    assert p["preview"]["recipient"] == "billing"
    call("/proposals/"+p["id"],dict(**token(p),amount_sen=1),422,"PATCH")
    edited = call("/proposals/"+p["id"],dict(**token(p),wording="courteous"),method="PATCH")
    assert edited["version"] == 2 and edited["digest"] != p["digest"]
    b.decision(p,"old",status=409)
    b.decision(edited,"reject","reject")
    with sqlite3.connect(path) as db:
        assert db.execute("SELECT count(*) FROM outbox").fetchone() == (0,)
    approved = b.preview()
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: b.decision(approved),range(2)))
    assert results[0] == results[1]
    b.decision(approved,"decision","reject",409)
    b.decision(approved,"second",status=409)
    b.reply("billing","Acknowledged.")
    assert b.finding()["state"] == "Awaiting completion" and b.case()["issues"][0]["invoice_revision"] == 1
    component = approved["preview"]["effect"]["component"]
    bad = billing(approved,"wrong",components=json.dumps([{**component,"coverage":"elsewhere"}]),external_id="wrong-id")
    b.reply("billing","Wrong coverage.",[bad])
    assert "does not uniquely match" in b.finding()["reason"]
    with sqlite3.connect(path) as db:
        assert db.execute("SELECT count(*) FROM credit_entry").fetchone() == (0,)
        assert db.execute("SELECT count(*) FROM remedy WHERE state='staged'").fetchone() == (1,)
    good = billing(approved)
    matched = b.reply("billing","Posted the authorized credit.",[good])
    done = b.finding()
    assert done["state"] == "Resolved" and done["completion"]["posted_sen"] == 20000
    assert matched["completion_receipts"] == [done["completion"]]
    assert b.import_row({**good,"filename":"repeat.csv"})["completion_receipts"] == matched["completion_receipts"]
    assert b.finding()["completion"] == done["completion"] and b.decision(approved) == results[0]
    assert b.case()["state"] == "Open" and b.case()["issues"][0]["invoice_revision"] == 2
    with sqlite3.connect(path) as db:
        assert db.execute("SELECT amount_sen FROM credit_entry").fetchall() == [(20000,)]
        assert db.execute("SELECT count(*) FROM outbox").fetchone() == (1,)
        assert not db.execute("PRAGMA foreign_key_check").fetchall()


def test_replacement_requires_approved_identity_and_signed_units(desk):
    call,path = desk
    b = Branch(call)
    b.final_shortage()
    auth = record("replacement_authorization","authorization",order="PO-D01",coverage="D01-tail",
                  quantity_boxes=10,unit="box",approved="yes")
    b.reply("warehouse","Authorized replacement attached.",[auth])
    p = b.preview()
    assert p["preview"]["action"] == "replacement" and p["preview"]["recipient"] == "warehouse"
    b.decision(p)
    effect = p["preview"]["effect"]
    fields = dict(invoice="INV-D01",remedy=p["id"],status="received",shipment="LOAD-D01",line="PO-D01-1",
                  receipt_id=effect["receipt_id"],receiving_event=effect["receiving_event"],unit="box",signed="yes",accepted_boxes=10)
    for idx,override in enumerate([{"receipt_id":"old-slip"},{"signed":"no"},{"accepted_boxes":9}]):
        # A verified new version can supersede the incorrect receiving record.
        row = record("replacement_completion","replacement",**{**fields,**override})
        row["content"] = row["content"].replace("replacement,1,","replacement,"+str(idx+1)+",")
        b.import_row(row)
        assert b.finding()["state"] == "Awaiting completion" and b.finding()["owner"] == "receiving"
    row = record("replacement_completion","replacement",**fields)
    row["content"] = row["content"].replace("replacement,1,","replacement,4,")
    b.reply("receiving","Signed replacement received.",[row])
    receipt = b.finding()["completion"]
    assert receipt["quantity_boxes"] == 10 and receipt["posted_sen"] == 0
    b.import_row(row)
    assert b.finding()["completion"] == receipt
    with sqlite3.connect(path) as db:
        assert db.execute("SELECT count(*) FROM credit_entry").fetchone() == (0,)


def completed_replacement(call):
    b = Branch(call)
    b.final_shortage()
    b.reply("warehouse", "Authorized replacement.", [record("replacement_authorization", "auth", order="PO-D01",
           coverage="D01-tail", quantity_boxes=10, unit="box", approved="yes")])
    proposal = b.preview()
    b.decision(proposal)
    effect = proposal["preview"]["effect"]
    def receipt(version, source_id="replacement", **changes):
        fields = dict(invoice="INV-D01", remedy=proposal["id"], status="received", shipment=effect["shipment"],
                      line="PO-D01-1", receipt_id=effect["receipt_id"], receiving_event=effect["receiving_event"],
                      unit="box", signed="yes", accepted_boxes=10)
        return record("replacement_completion", source_id, version=version, **(fields | changes))
    b.import_row(receipt(1))
    return b, receipt


@pytest.mark.parametrize("change,closed", [
    ({"accepted_boxes":9}, False), ({"accepted_boxes":9}, True), ({"signed":"no"}, False),
    ({"receipt_id":"different-slip"}, False), ({"receiving_event":"different-event"}, False),
])
def test_revised_replacement_receipt_requires_receiving_reconciliation(desk, change, closed):
    call, path = desk
    b, receipt = completed_replacement(call)
    original = b.finding()["completion"]
    def update(kind="final", status=200):
        return call(b.path+"/updates", dict(kind=kind, expected_revision=b.case()["facts_revision"]), status)
    def close(status=200):
        return call(b.path+"/closure", dict(expected_revision=b.case()["facts_revision"], outcome_reason="Explained"), status)
    b.import_row(receipt(1))
    b.import_row(receipt(2))
    assert b.finding()["state"] == "Resolved"
    stale = update()
    if closed:
        b.decision(stale, "initial-final")
        close()
    b.import_row(receipt(3, **change))
    disputed = b.finding()
    assert (disputed["state"], disputed["owner"], disputed["completion"]) == ("Needs review", "receiving", original)
    assert {"replacement@1","replacement@3"} <= set(disputed["sources"])
    assert b.case()["state"] == "Open" and b.case()["final_blocker"]
    update(status=409)
    close(409)
    if not closed:
        b.decision(stale, "stale-final", status=409)
    interim = update("interim")["preview"]["text"]
    assert "Receiving confirmed replacement" not in interim and "receiving" in interim.lower()
    b.import_row(receipt(4))
    assert b.finding()["state"] == "Resolved" and b.finding()["completion"] == original
    final = update()
    assert "Receiving confirmed replacement of 10 boxes" in final["preview"]["text"]
    assert "replacement@4" in final["preview"]["sources"]
    b.decision(final, "fresh-final")
    close()
    with sqlite3.connect(path) as db:
        assert db.execute("SELECT count(*) FROM delivery_completion").fetchone() == (1,)
        assert db.execute("SELECT count(*) FROM credit_entry").fetchone() == (0,)


@pytest.mark.parametrize("changed", [True, False])
def test_upgrade_rechecks_completed_replacement_without_replaying_it(desk, monkeypatch, changed):
    from alembic import command
    from alembic.config import Config
    from desk import delivery_workflow

    call, path = desk
    config = Config("alembic.ini")
    command.downgrade(config, "014_receipt_and_payment_holds")
    with monkeypatch.context() as legacy:
        legacy.setattr(delivery_workflow, "reconcile_received_replacement", lambda *args: None)
        b, receipt = completed_replacement(call)
        if changed:
            b.import_row(receipt(2, accepted_boxes=9))
        final = call(b.path+"/updates", dict(kind="final", expected_revision=b.case()["facts_revision"]))
        b.decision(final, "send-before-upgrade")
        call(b.path+"/closure", dict(expected_revision=b.case()["facts_revision"], outcome_reason="Explained"))
    original = b.finding()["completion"]
    assert b.case()["state"] == "Closed"
    command.upgrade(config, "head")
    assert b.case()["state"] == ("Open" if changed else "Closed")
    assert b.finding()["owner"] == ("receiving" if changed else "AR clerk")
    assert b.finding()["completion"] == original and len(b.case()["updates"]) == 1
    with sqlite3.connect(path) as db:
        assert db.execute("SELECT count(*) FROM delivery_completion").fetchone() == (1,)


def test_conflicting_copy_of_received_event_requires_reconciliation(desk):
    call, path = desk
    b, receipt = completed_replacement(call)
    original = b.finding()["completion"]
    b.import_row(receipt(1, "another-event", receiving_event="unrelated", accepted_boxes=2))
    assert b.finding()["state"] == "Resolved"
    b.import_row(receipt(1, "receiving-copy", accepted_boxes=8))
    assert b.finding()["completion_disputed"] and b.finding()["owner"] == "receiving"
    assert {"replacement@1", "receiving-copy@1"} <= set(b.finding()["sources"])
    b.import_row(receipt(2, "receiving-copy"))
    assert b.finding()["state"] == "Resolved" and b.finding()["completion"] == original
    with sqlite3.connect(path) as db:
        assert db.execute("SELECT count(*) FROM delivery_completion").fetchone() == (1,)


@pytest.mark.parametrize("upgrade", [False, True])
def test_receiving_finding_links_account_import_to_affected_case(desk, monkeypatch, upgrade):
    from alembic import command
    from alembic.config import Config
    from desk import api

    call, path = desk
    if upgrade:
        command.downgrade(Config("alembic.ini"), "015_recheck_transfer_receiving")
    b, receipt = completed_replacement(call)
    other = Branch(call, "D12")
    call("/imports", receipt(1, "new-receiving-copy", invoice="INV-other", line="other-line",
                             shipment="other-shipment", accepted_boxes=9))
    ref = "new-receiving-copy@1"
    finding = b.finding()
    assert finding["completion_disputed"] and ref in finding["sources"]
    if upgrade:
        # The previous schema persisted the finding without linking this version.
        with sqlite3.connect(path) as db:
            db.execute("DELETE FROM evidence_link WHERE w=? AND a=? AND complaint=? AND source=? AND version=1",
                       (WORKSPACE, ACCOUNT, b.case_id, "new-receiving-copy"))
        before = b.case()["facts_revision"]
        command.upgrade(Config("alembic.ini"), "head")
        assert b.case()["facts_revision"] == before and b.finding() == finding
    endpoint = "/sources/" + ref
    assert call(b.path+endpoint)["parsed_fields"]["accepted_boxes"] == 9
    assert call(b.path+"/sources/replacement@1")["parsed_fields"]["accepted_boxes"] == 10
    call(other.path+endpoint, status=404)
    with sqlite3.connect(path) as db:
        db.execute("INSERT INTO customer VALUES (?,?)", (WORKSPACE, "other-receiving-account"))
    monkeypatch.setattr(api, "ACCOUNT", "other-receiving-account")
    call("/session", {})
    call(b.path+endpoint, status=404)


def test_inconclusive_transit_handoff(desk):
    call,path = desk
    b = Branch(call,"D12")
    p = b.preview()
    assert p["preview"]["recipient"] == "delivery investigator"
    assert "carrier proof" in p["preview"]["text"] and "LOAD-D12" in p["preview"]["text"]
    b.decision(p)
    text = json.loads((DEV/"threads/D12.json").read_text())["events"][1]["text"]
    b.reply("warehouse",text,request_ref=p["id"])
    b.reply("carrier","No proof is available.",request_ref=p["id"])
    b.import_row(export("dispatch","D12",source_id="repeat-dispatch"))
    f = b.finding()
    assert (f["unverified"],f["owner"],f["request"],f["action"]) == (10,"delivery investigator",p["id"],None)
    assert f["state"] == "Awaiting evidence" and b.case()["state"] == "Open"
    assert len(f["sources"]) == 4 and f["final_unshipped"] == 0
    with sqlite3.connect(path) as db:
        assert db.execute("SELECT count(*) FROM requirement WHERE open=1").fetchone() == (1,)
        assert db.execute("SELECT count(*) FROM outbox").fetchone() == (1,)
        assert db.execute("SELECT count(*) FROM remedy").fetchone() == (0,)


def test_quarantined_active_version_blocks_until_verified_supersession(desk):
    call,_ = desk
    b = Branch(call)
    p = b.preview()
    call("/imports",{**export("receipt",accepted_boxes=45),"case_id":b.case_id},409)
    f = b.finding()
    assert f["state"] == "Needs review" and "receipt-D01-signed@1" in f["reason"]
    b.decision(p,status=409)
    b.import_row(export("receipt",version=2))
    assert b.finding()["signed"] == 40 and b.finding()["action"] == "request"


def test_identified_split_shipment_uses_its_own_coverage(desk):
    call,_ = desk
    b = Branch(call)
    b.import_row(export("dispatch",version=2,dispatched_boxes=40,final="yes"))
    b.import_row(export("dispatch",source_id="second-load",shipment="LOAD-B",dispatched_boxes=10,final="yes"))
    f = b.finding()
    assert (f["line_billed"],f["billed"],f["signed"],f["action"]) == (50,40,40,"explanation")
    case = b.case()
    msg = case["messages"][0]
    call(b.path+"/issues",dict(message=msg["id"],request_key="split-load",expected_revision=case["facts_revision"],
         claims=[dict(span=msg["body"],category="delivery",invoice="INV-D01",line="PO-D01-1",coverage="LOAD-B")]),method="PUT")
    f = b.finding()
    assert (f["target"],f["billed"],f["signed"],f["unverified"],f["owner"]) == ("LOAD-B",10,0,10,"delivery investigator")


def test_late_overlap_holds_staged_credit(desk):
    call,path = desk
    b = Branch(call)
    b.final_shortage()
    p = b.preview()
    b.decision(p)
    b.reply("receiving","New signed proof for the same tail.",[export("receipt",index=1,coverage="D01-tail")])
    b.reply("billing","Posted.",[billing(p)])
    assert b.finding()["state"] == "Needs review" and "overlaps" in b.finding()["reason"]
    assert b.case()["issues"][0]["invoice_revision"] == 1
    with sqlite3.connect(path) as db:
        assert db.execute("SELECT state FROM remedy").fetchall() == [("held",)]
        assert db.execute("SELECT count(*) FROM delivery_completion").fetchone() == (0,)


def test_abort_then_replay_from_a_fresh_process(desk):
    call,path = desk
    b = Branch(call)
    b.final_shortage()
    p = b.preview()
    payload = Decision(**token(p),request_key="decision",decision="approve")
    engine = engine_for_demo()
    with sqlite3.connect(path) as db:
        db.execute("""CREATE TRIGGER interrupt_decision BEFORE INSERT ON action_receipt
            BEGIN SELECT RAISE(ABORT,'interrupted before receipt'); END""")
    with pytest.raises(IntegrityError,match="interrupted before receipt"), engine.begin() as db:
        decide(db,(WORKSPACE,ACCOUNT),p["id"],payload,"Demo AR clerk")
    engine.dispose()
    assert b.case()["facts_revision"] == p["preview"]["facts_revision"]
    with sqlite3.connect(path) as db:
        for table in ("action_receipt","outbox","remedy"):
            assert db.execute("SELECT count(*) FROM "+table).fetchone() == (0,)
        db.execute("DROP TRIGGER interrupt_decision")
    receipt = b.decision(p)
    script = """import json,sys
from fastapi.testclient import TestClient
from desk.api import app
with TestClient(app) as client:
    client.post('/session').raise_for_status()
    result=client.post('/proposals/'+sys.argv[1]+'/decisions',json=json.load(sys.stdin))
    result.raise_for_status()
    print(result.text)
"""
    fresh = subprocess.run([sys.executable,"-c",script,p["id"]],input=payload.model_dump_json(),
                           capture_output=True,text=True,check=True)
    assert json.loads(fresh.stdout) == receipt


def test_overlapping_scopes_across_complaints_and_conflicting_proof(desk):
    call,path = desk
    b = Branch(call)
    b.import_row(export("receipt",index=1,coverage="D01-dockA"))
    assert b.finding()["state"] == "Needs review" and "overlap" in b.finding()["reason"]
    assert b.case()["signed_totals"][0]["boxes"] == 0
    b.import_row(export("receipt",index=1,version="2",signed="no"))
    b.final_shortage()
    first = b.preview()
    second = call("/inbox/events",dict(sender="customer",message_id="another",text="Ten missing on INV-D01."))
    second_path = "/cases/"+second["case_id"]
    other = call(second_path+"/issues",dict(message=second["receipt_id"],request_key="another",
                 expected_revision=second["facts_revision"],claims=[dict(category="delivery",span="Ten missing",
                 invoice="INV-D01",line="PO-D01-1",coverage="Whole line")]),method="PUT")
    competing = call(second_path+"/proposals",dict(issue=other["issues"][0]["id"],expected_revision=other["facts_revision"]))
    with ThreadPoolExecutor(max_workers=2) as pool:
        def approve(p):
            try:
                return b.decision(p,p["id"])
            except AssertionError as exc:
                assert "Coverage already reserved" in str(exc) or "Preview changed" in str(exc)
                return None
        results = list(pool.map(approve,[first,competing]))
    assert sum(bool(r) for r in results) == 1
    with sqlite3.connect(path) as db:
        assert db.execute("SELECT count(*) FROM remedy").fetchone() == (1,)
        assert db.execute("SELECT count(*) FROM action_receipt").fetchone() == (1,)

@pytest.mark.parametrize("kind", ["approval","billing_completion"])
def test_independent_shortage_credit_blocks_second_approval(desk, kind):
    call, path = desk
    case = Branch(call)
    case.final_shortage()
    preview = case.preview()
    prior = billing(preview,source="historical-credit",remedy="external-remedy")
    if kind=="approval":
        prior = {**prior,"adapter":"approval","content":prior["content"].replace(",posted,",",staged,")}
    case.import_row(prior)
    finding = case.finding()
    assert finding["action"] is None and finding["state"]=="Needs review"
    assert "historical-credit@1" in finding["sources"]
    call(case.path+"/proposals",dict(issue=case.issue,expected_revision=case.case()["facts_revision"]),409)
    case.decision(preview,"stale",status=409)
    with sqlite3.connect(path) as db:
        assert db.execute("SELECT count(*) FROM remedy").fetchone()[0]==0
        assert db.execute("SELECT count(*) FROM credit_entry").fetchone()[0]==0
