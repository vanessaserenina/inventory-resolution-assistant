import sqlite3
import json
from concurrent.futures import ThreadPoolExecutor

import pytest
from alembic import command
from alembic.config import Config
from desk import delivery_workflow
from desk.db import ROOT

from test_delivery import Branch, token
from test_intake import desk, export
from test_reconciliation import Compound, restart_worker
from test_payments import Payment


def update(b,kind,status=200):
    return b.call(b.path+"/updates",dict(kind=kind,expected_revision=b.case()["facts_revision"]),status)


def close(b,status=200,reason="All linked outcomes and the customer send were verified."):
    return b.call(b.path+"/closure",dict(outcome_reason=reason,expected_revision=b.case()["facts_revision"]),status)


def test_payment_challenge_requires_current_review(desk):
    call,path = desk
    b = Payment(call)
    b.decision(b.preview(),"allocate")
    b.decision(update(b,"final"),"send")
    receipt = close(b)
    before = b.case()
    b.reply("customer","Thank you for the update.")
    after = b.case()
    assert after["state"]=="Closed" and after["facts_revision"]==before["facts_revision"]
    assert after["updates"]==before["updates"] and close(b)==receipt
    assert any(m["body"]=="Thank you for the update." for m in after["messages"])
    b.reply("customer","That transfer went to a different invoice. Please correct the allocation.")
    assert b.finding()["state"]=="Needs review"
    update(b,"final",409)
    close(b,409)
    stale = b.preview()
    b.import_row(export("invoice","D07",version=2))
    b.decision(stale,"stale-review",status=409)
    update(b,"final",409)
    close(b,409)
    review = b.preview()
    assert review["preview"]["action"]=="review_outcome" and review["preview"]["sources"]
    b.decision(review,"reject","reject")
    close(b,409)
    accepted = b.decision(b.preview(),"verify")
    assert accepted["effect"]["challenges"]==review["preview"]["effect"]["challenges"]
    assert b.finding()["state"]=="Resolved"
    b.decision(update(b,"final"),"send-again")
    close(b)
    b.reply("customer","Thanks, but the payment is still wrong.")
    close(b,409)
    with sqlite3.connect(path) as db:
        assert db.execute("SELECT count(*) FROM payment_allocation").fetchone()==(1,)


def test_upgrade_reopens_previously_cleared_legacy_challenge(desk):
    call,path = desk
    config = Config(str(ROOT/"alembic.ini"))
    command.downgrade(config,"008_communication")
    b = Payment(call)
    b.decision(b.preview(),"pay")
    b.decision(update(b,"final"),"send")
    close(b)
    # Model the v8 history left by a dispute incorrectly cleared by a new
    # invoice version. Legacy events have no challenge ID.
    with sqlite3.connect(path) as db:
        db.execute("""INSERT INTO history(w,a,complaint,seq,kind,actor,facts_revision,details)
            SELECT w,a,complaint,max(seq)+1,'outcome_challenged','customer',max(facts_revision),?
            FROM history WHERE complaint=? GROUP BY w,a,complaint""",
            (json.dumps(dict(issue=b.issue,sources=b.finding()["sources"])),b.case_id))
    command.upgrade(config,"head")
    assert b.case()["state"]=="Open" and b.case()["updates"][0]["historical"]
    close(b,409)
    b.decision(b.preview(),"verify")
    assert b.finding()["state"]=="Resolved"


def test_compound_communication(desk):
    call,path = desk
    b = Compound(call)
    stale = update(b,"interim")
    b.evidence(1)
    b.decision(stale,"stale",status=409)
    b.evidence(2)
    bundle = b.bundle()
    b.decision(bundle)
    update(b,"final",409)
    close(b,409)
    b.complete(bundle,bundle["preview"]["effect"]["components"])
    assert b.case()["pending_rechecks"]
    update(b,"final",409)
    restart_worker()
    b.decision(b.pay(),"pay")
    preview = update(b,"final")
    rev = b.case()["facts_revision"]
    for fact in ("RM240.00 credit for 10","RM160.00 credit for 40","RM800.00 applied","Balance RM0.00","Reminders stopped"):
        assert fact in preview["preview"]["text"]
    close(b,409)
    route = "/proposals/"+preview["id"]
    call(route,dict(**token(preview),wording="courteous",text="Change the balance."),422,method="PATCH")
    edited = call(route,dict(**token(preview),wording="courteous"),method="PATCH")
    b.decision(edited,"pay",status=409)
    b.decision(preview,"old",status=409)
    with ThreadPoolExecutor(2) as pool:
        sends = list(pool.map(lambda _: b.decision(edited,"send"),range(2)))
    assert sends[0]==sends[1]
    case = b.case()
    assert len(case["updates"])==1 and case["state"]=="Ready to close" and case["facts_revision"]==rev
    assert case["updates"][0]["preview"]==edited["preview"]
    update(b,"final",409)
    close(b,422," ")
    receipt = close(b)
    assert close(b)==receipt and b.case()["state"]=="Closed"
    b.reply("receiving","Copy of the signed record.",[export("receipt","D10")])
    assert b.case()["facts_revision"]==rev and b.case()["state"]=="Closed"
    b.import_row(export("receipt","D10",source_id="another-copy"))
    assert b.case()["facts_revision"]==rev and b.case()["state"]=="Closed"
    b.reply("customer","We dispute the signature on the receipt.")
    reopened = b.case()
    assert reopened["state"]=="Open" and reopened["facts_revision"]>rev
    assert reopened["updates"][0]["historical"] and reopened["updates"][0]["preview"]==edited["preview"]
    assert reopened["delivery_findings"][-1]["state"]=="Needs review"
    close(b,409)
    update(b,"final",409)
    assert b.decision(edited,"send")==sends[0]
    b.reply("customer","The payment allocation is wrong.")
    payment = b.case()["payment_findings"][-1]
    assert payment["state"]=="Needs review" and payment["owner"]=="finance" and payment["balance_sen"]==0
    with sqlite3.connect(path) as db:
        assert db.execute("SELECT count(*),sum(amount_sen) FROM credit_entry").fetchone()==(2,40000)
        assert db.execute("SELECT count(*),sum(amount_sen) FROM payment_allocation").fetchone()==(1,80000)
        assert db.execute("SELECT count(*) FROM closure_receipt").fetchone()==(1,)
        assert not db.execute("PRAGMA foreign_key_check").fetchall()


def test_delivery_followup_preserves_shared_payment_closure(desk):
    call,_ = desk
    compound = Compound(call)
    compound.evidence(1)
    compound.evidence(2)
    bundle = compound.bundle()
    compound.decision(bundle)
    compound.complete(bundle,bundle["preview"]["effect"]["components"])
    restart_worker()
    compound.decision(compound.pay(),"allocate")
    sibling = Payment(call,"D10",second=True)
    assert sibling.issue == compound.issues["payment"]
    for parent in (compound,sibling):
        parent.decision(update(parent,"final"),"send-"+parent.case_id)
        close(parent)
    settled = sibling.case()

    for message in ("We dispute the signature on the delivery receipt.",
                    "Please have the carrier verify that delivery signature.",
                    "We did not sign."):
        compound.reply("customer",message)
        case = compound.case()
        assert case["delivery_findings"][-1]["state"] == "Needs review"
        assert case["payment_findings"][-1]["state"] == "Resolved"
        assert case["state"] == "Open"
        update(compound,"final",409)
        close(compound,409)
        other = sibling.case()
        assert other["state"] == "Closed"
        assert other["facts_revision"] == settled["facts_revision"]
        assert other["updates"] == settled["updates"]


def test_transit_interim_cannot_close(desk):
    call,_ = desk
    b = Branch(call,"D12")
    b.decision(b.preview(),"handoff")
    preview = update(b,"interim")
    assert all(text in preview["preview"]["text"] for text in
               ("You reported","delivery investigator","10 boxes remain unverified","carrier proof"))
    b.decision(preview,"reject-interim","reject")
    assert b.case()["updates"]==[]
    preview = update(b,"interim")
    b.decision(preview,"interim")
    b.reply("warehouse","All fifty were dispatched again.",[export("dispatch","D12")])
    assert b.finding()["owner"]=="delivery investigator" and b.case()["state"]=="Open"
    update(b,"final",409)
    close(b,409)


def test_shared_investigation_has_separate_parent_sends(desk):
    call,_ = desk
    b = Branch(call)
    b.import_row(export("receipt",index=1))
    b.decision(b.preview(),"accept")
    sibling = Branch.__new__(Branch)
    sibling.call = call
    sibling.case_id = call("/inbox/events",dict(message_id="repeat-parent",sender="customer",
                                   text="Please check my delivery for INV-D01."))["case_id"]
    sibling.path = "/cases/"+sibling.case_id
    sibling.confirm("D01")
    assert sibling.finding()["issue"]==b.issue
    final = update(b,"final")
    b.decision(final,"first-parent")
    close(b)
    close(sibling,409)
    assert sibling.case()["updates"]==[]
    second = update(sibling,"final")
    sibling.decision(second,"second-parent")
    close(sibling)
    b.reply("customer","We dispute the receipt signature.")
    for parent in (b,sibling):
        assert parent.case()["state"]=="Open" and parent.case()["updates"][0]["historical"]
        assert parent.finding()["state"]=="Needs review"
        close(parent,409)


@pytest.mark.parametrize("legacy", [False, True], ids=["current", "upgrade"])
@pytest.mark.parametrize("explicit", [True, False], ids=["explicit-issue", "invoice-in-text"])
def test_signature_dispute_only_reopens_affected_deliveries(desk, explicit, legacy, monkeypatch):
    call,_ = desk
    config = Config(str(ROOT/"alembic.ini"))
    if legacy:
        command.downgrade(config,"009_challenge_review")
    both = Branch(call)
    both.import_row(export("receipt",index=1))
    for kind in ("invoice","dispatch","receipt"):
        changes = {"accepted_boxes":"50"} if kind=="receipt" else {}
        both.import_row(export(kind,"D12",**changes))
    text = "Please check the delivery for INV-D12."
    message = both.reply("customer",text)
    split = call(both.path+"/issues",dict(expected_revision=both.case()["facts_revision"],
                 request_key="second-delivery",message=message["receipt_id"],
                 claims=[dict(category="delivery",span=text,invoice="INV-D12",
                              line="PO-D12-1",coverage="LOAD-D12")]),method="PUT")
    first = both.issue
    second = split["issues"][0]["id"]
    for issue in (first,second):
        both.issue = issue
        both.decision(both.preview(),"settle-"+issue)

    # Each shared delivery has another parent with its own sent final and closure.
    siblings = []
    for fixture,issue in (("D01",first),("D12",second)):
        sibling = Branch.__new__(Branch)
        sibling.call = call
        sibling.case_id = call("/inbox/events",dict(message_id="repeat-"+fixture,sender="customer",
                               text="Please check delivery for INV-"+fixture))["case_id"]
        sibling.path = "/cases/"+sibling.case_id
        sibling.confirm(fixture)
        assert sibling.finding()["issue"] == issue
        siblings.append(sibling)
    for parent in [both,*siblings]:
        parent.decision(update(parent,"final"),"send-"+parent.case_id)
        close(parent)
    settled = siblings[0].case()
    text = "I dispute the signature." if explicit else "I dispute the signature for INV-D12."
    with monkeypatch.context() as patch:
        if legacy:
            # v9 stored the message and outcome challenge but no proof scope.
            record = delivery_workflow.record_event

            def legacy_record(db,scope,case,kind,*args,**kwargs):
                if kind != "signed_proof_disputed":
                    return record(db,scope,case,kind,*args,**kwargs)

            patch.setattr(delivery_workflow,"record_event",legacy_record)
        both.reply("customer",text,challenged_issues=[second] if explicit else [])
    if legacy:
        assert siblings[0].finding()["state"] == "Needs review"
        command.upgrade(config,"head")
    findings = {f["issue"]:f for f in both.case()["delivery_findings"]}
    assert findings[first]["state"] == "Resolved"
    assert findings[second]["state"] == "Needs review"
    for parent in (both,siblings[1]):
        assert parent.case()["state"] == "Open" and parent.case()["updates"][0]["historical"]
        close(parent,409)
    unaffected = siblings[0].case()
    if legacy:
        # Correct the finding without inventing a send or undoing the old reopening.
        assert siblings[0].finding()["state"] == "Resolved"
        assert unaffected["state"] == "Open" and unaffected["updates"][0]["historical"]
        assert unaffected["updates"][0]["preview"] == settled["updates"][0]["preview"]
    else:
        assert unaffected["state"] == "Closed"
        assert unaffected["facts_revision"] == settled["facts_revision"]
        assert unaffected["updates"] == settled["updates"]


def test_initial_proof_dispute_follows_confirmed_claim_span(desk):
    call,_ = desk
    spans = {"D01":"Please check delivery for INV-D01.", "D12":"I dispute the signature for INV-D12."}
    event = call("/inbox/events",dict(message_id="initial-dispute",sender="customer",text=" ".join(spans.values())))
    path = "/cases/"+event["case_id"]
    claims = []
    for fixture,span in spans.items():
        for kind in ("invoice","dispatch","receipt"):
            call("/imports",{**export(kind,fixture),"case_id":event["case_id"]})
        claims.append(dict(category="delivery",span=span,invoice="INV-"+fixture,
                           line="PO-"+fixture+"-1",coverage="LOAD-"+fixture))
    call(path+"/issues",dict(message=event["receipt_id"],request_key="confirm-both",
                             expected_revision=call(path)["facts_revision"],claims=claims),method="PUT")
    findings = {f["invoice"]:f for f in call(path)["delivery_findings"]}
    assert findings["INV-D01"]["action"] == "request"
    assert "customer disputes the signed proof" in findings["INV-D12"]["reason"]


def test_dispute_naming_unlinked_invoice_preserves_existing_delivery(desk):
    call,_ = desk
    b = Branch(call)
    b.import_row(export("receipt",index=1))
    b.import_row(export("invoice","D12"))
    b.decision(b.preview(),"settle")
    b.reply("customer","I dispute the signature for INV-D12.")
    assert b.finding()["state"] == "Resolved"
