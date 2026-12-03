import sqlite3
from concurrent.futures import ThreadPoolExecutor

from test_delivery import Branch, token
from test_intake import desk, export
from test_reconciliation import Compound, restart_worker


def update(b,kind,status=200):
    return b.call(b.path+"/updates",dict(kind=kind,expected_revision=b.case()["facts_revision"]),status)


def close(b,status=200,reason="All linked outcomes and the customer send were verified."):
    return b.call(b.path+"/closure",dict(outcome_reason=reason,expected_revision=b.case()["facts_revision"]),status)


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
