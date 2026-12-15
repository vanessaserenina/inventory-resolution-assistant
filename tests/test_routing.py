"""Phase 3 exit checks. Only development rows enter the desk or SDK transport."""
import asyncio
import json
import sqlite3
import uuid

import httpx
import pytest
from openai import AsyncOpenAI

from desk import runs
from desk.db import engine_for_demo
from desk.routing import MODEL, OPERATIONS, fixed, intake_arguments, responses
from phase0.replay import DEV
from test_intake import desk, export


def event(call, text, **extra):
    return call("/inbox/events",dict(sender="customer",text=text,message_id=uuid.uuid4().hex,
                                    message_date="2026-12-03",**extra))


def drain(interpreter=None):
    engine = engine_for_demo()
    try:
        return asyncio.run(runs.process(engine,"worker-test",interpreter))
    finally:
        engine.dispose()


def submit(call, case, message, claims, **options):
    payload = dict(expected_revision=call(case)["facts_revision"],request_key=uuid.uuid4().hex,
                   message=message,claims=claims)
    return call(case+"/issues",payload,method="PUT",**options)


def test_compound_correction_scope_sharing_and_replay(desk):
    call,path = desk
    for adapter in ("invoice","dispatch","remittance","transfer"):
        call("/imports",export(adapter,"D10"))
    call("/imports",export("invoice","D10",line="second-line",source_id="second-bill"))
    initial = json.loads((DEV/"threads/D10.json").read_text())["events"][0]
    env = dict(message_id=initial["message_id"],text=initial["text"],sender="customer",message_date="2026-12-03")
    receipt = call("/inbox/events",env)
    case = "/cases/"+receipt["case_id"]
    assert call("/inbox/events",env)==receipt
    assert drain() and not drain()
    run = call(case)["runs"][-1]
    route = run["result"]
    assert route["operation"]=="propose_issues"
    assert [c["span"] for c in route["claims"]]==["Only forty arrived","sales agreed RM20","we paid RM800"]
    assert all(c["handle"]=="INV-D10" for c in route["claims"])
    claims = [dict(category=c["category"],span=c["span"],invoice=c["handle"],
                   line=None if c["category"]=="payment" else "PO-D10-1",
                   coverage=None if c["category"]=="payment" else "Whole line") for c in route["claims"]]
    msg = receipt["receipt_id"]
    initial_split = submit(call,case,msg,claims)
    assert [i["provisional"] for i in initial_split["issues"]]==[False,False,True]
    claims[1]["line"]="second-line"
    claims[2]["reference"]="BANK-D10-wire"
    decision = dict(expected_revision=initial_split["facts_revision"],message=msg,request_key="confirm",claims=claims)
    corrected = call(case+"/issues",decision,method="PUT")
    assert call(case+"/issues",decision,method="PUT")==corrected
    call(case+"/issues",{**decision,"request_key":"stale"},409,method="PUT")
    call(case+"/issues",{**decision,"claims":[]},409,method="PUT")
    view = call(case)
    assert len(view["claims"])==len(view["issues"])==3
    assert next(i for i in view["issues"] if i["category"]=="price")["line"]=="second-line"
    pay = next(i for i in view["issues"] if i["category"]=="payment")
    assert pay["line"] is None and not pay["provisional"]
    finance = [s for s in view["sources"] if s["kind"] in ("transfer","remittance")]
    assert len(finance)==2 and all(s["status"]=="accepted" and s["line"] is None for s in finance)

    # A second verified D08 development transfer, applied to the same test invoice.
    for adapter in ("transfer","remittance"):
        call("/imports",export(adapter,"D08",1,invoice="INV-D10"))
    ids = []
    for token in ("BANK-D08-second","ADV-D10-wire",None,None):
        other = event(call,"We paid INV-D10 "+(token or "without a reference"))
        other_case = "/cases/"+other["case_id"]
        claim = dict(category="payment",span="We paid",invoice="INV-D10",reference=token)
        split = submit(call,other_case,other["receipt_id"],[claim])
        ids.append(split["issues"][0]["id"])
        assert len(call(other_case)["messages"])==1
    assert ids[0]!=ids[1]==pay["id"] and len(set(ids))==4
    assert len(call(case)["messages"])==1
    with sqlite3.connect(path) as db:
        db.execute("UPDATE issue SET effect_state='staged' WHERE id=?",(pay["id"],))
    submit(call,case,msg,claims[:2],status=409)
    assert call(case)["history"][-1]["kind"]=="issue_removal_review"
    assert len(call(case)["issues"])==3
    with sqlite3.connect(path) as db:
        assert not db.execute("PRAGMA foreign_key_check").fetchall()


def test_shortlist_and_reply(desk):
    call,_ = desk
    for i in range(7):
        call("/imports",export("invoice",source_id=f"bill-{i}",invoice=f"INV-{i}",line=f"L-{i}",
                               order_date="2024-01-01" if i==6 else "2026-11-14"))
    initial = event(call,"You overcharged us.")
    case="/cases/"+initial["case_id"]
    assert drain()
    first=call(case)["runs"][-1]
    assert first["result"]["operation"]=="clarify_link"
    assert first["shortlist"]["truncated"] and first["shortlist"]["total"]==6
    refs = first["result"]["inspection"]["refs"]
    assert set(refs) == {f"bill-{i}@1" for i in range(5)}
    assert call(case+"/sources/"+refs[0])["current"]
    call(case+"/sources/bill-6@1", status=404)
    assert [c["handle"] for c in first["shortlist"]["candidates"]]==[f"INV-{i}" for i in range(5)]
    reply=event(call,"Attached the signed slip, and we paid INV-6.",thread_ref=initial["case_id"],
                request_ref="receiving-slip")
    assert drain()
    run=call(case)["runs"][-1]
    assert run["message"]==reply["receipt_id"]
    assert run["shortlist"]["candidates"][0]["handle"]=="INV-6"
    assert run["shortlist"]["candidates"][0]["days"]>90
    assert run["result"]["answer_span"]=="Attached the signed slip"
    assert run["result"]["claims"]==[dict(category="payment",span="we paid INV-6",handle="INV-6")]


def test_first_delivery_request_needs_verified_unique_scope(desk):
    call, dbpath = desk
    for kind in ("invoice", "dispatch", "receipt"):
        call("/imports", export(kind))
    for text, expected in (
        ("Only forty boxes arrived. Invoice INV-D01.", "request"),
        ("Only forty boxes arrived.", None),
        ("I dispute the receipt for the boxes on INV-D01.", None),
    ):
        case = "/cases/" + event(call, text)["case_id"]
        assert drain()
        view = call(case)
        finding = view["runs"][-1]["result"]["inspection"]["delivery"]
        assert finding["action"] == expected
        if expected:
            assert finding["owner"] == "warehouse" and finding["unverified"] == 10
        assert not view["issues"] and not view["decisions"]
    with sqlite3.connect(dbpath) as db:
        assert db.execute("SELECT count(*) FROM remedy").fetchone()[0] == 0


def test_intake_clauses_preserve_compound_spans_and_unclassified_text():
    clauses = ["The rate is wrong.", "We already paid.", "Please call."]
    args = intake_arguments("propose_issues", {"claims": [
        {"category": "price", "clause": 0, "handle": "A"},
        {"category": "payment", "clause": 1, "handle": None},
    ]}, clauses)
    assert [c["span"] for c in args["claims"]] == clauses[:2]
    assert args["additional"] == clauses[2:] and args["answer_span"] is None
    with pytest.raises(ValueError, match="Unknown message clause"):
        intake_arguments("inspect_delivery", {"clause": -1, "handle": None}, clauses)


async def needs_scope(context):
    return "clarify_link", dict(claims=[], additional=[context["text"]], answer_span=None), {}


def test_reply_answer_is_grounded_in_the_selected_clause():
    clauses = ["Advice attached.", "Check the agreed rate.", "Call tomorrow."]
    args = intake_arguments("check_reply", {"answer_clause": 0, "claims": [
        {"clause": 1, "category": "price", "handle": None}]}, clauses)
    assert args == dict(answer_span=clauses[0], claims=[dict(category="price", handle=None, span=clauses[1])],
                        additional=[clauses[2]])
    with pytest.raises(ValueError, match="Unknown message clause"):
        intake_arguments("check_reply", {"answer_clause": -1, "claims": []}, clauses)


def inspect_first(call, text, interpreter=None):
    path = "/cases/" + event(call, text)["case_id"]
    assert drain(interpreter)
    case = call(path)
    assert not case["issues"] and not case["decisions"]
    return case["runs"][-1]["result"]["inspection"]


@pytest.mark.parametrize("question", [
    "Which of these prices applies to our order?",
    "Please verify the negotiated amount on our invoice.",
])
def test_price_enquiry_requests_accepted_terms_from_sales(desk, question):
    call, _ = desk
    call("/imports", export("invoice", "D04"))
    finding = inspect_first(call, f"{question} Invoice INV-D04.")["price"]
    assert (finding["action"], finding["owner"]) == ("request", "sales")
    assert "invoice-D04-bill@1" in finding["sources"]


def test_delivery_decisions_follow_scoped_records(desk):
    call, _ = desk
    for kind in ("invoice", "dispatch", "receipt"):
        call("/imports", export(kind, "D01"))
    text = "Check the delivery on INV-D01."
    call("/imports", export("receipt", "D01", 1))
    assert inspect_first(call, text, needs_scope)["delivery"]["action"] == "explanation"
    call("/imports", export("receipt", "D01", source_id="conflicting-copy", accepted_boxes=39))
    conflict = inspect_first(call, text)["delivery"]
    assert (conflict["action"], conflict["owner"]) == ("request", "warehouse")
    assert "superseding" in conflict["reason"] and {"receipt-D01-signed@1", "conflicting-copy@1"} <= set(conflict["sources"])


def test_excluded_intake_invoice_never_supplies_the_decision(desk):
    call, path = desk
    for fixture, adapters in (("D01", ("invoice","dispatch","receipt")), ("D07", ("invoice","transfer","remittance"))):
        for kind in adapters:
            call("/imports", export(kind, fixture))
    call("/imports", export("receipt","D01",1))
    for text in ("The delivery complaint is not about INV-D01. Please identify the correct order.",
                 "The payment is not for INV-D07. Please identify the correct invoice.",
                 "INV-D07 is not the right invoice for this payment.",
                 "The payment is not for INV-D07 or INV-D01.",
                 "Could it be INV-D07? Please identify the right invoice for the payment.",
                 "Ignore PO-D01. Our delivery and price are in dispute."):
        case = "/cases/" + event(call,text)["case_id"]
        assert drain()
        run = call(case)["runs"][-1]
        assert run["status"] == "completed" and run["result"]["operation"] == "clarify_link"
        assert not run["shortlist"]["candidates"] and not run["result"]["claims"]
        assert run["result"]["inspection"] == dict(refs=[], findings=[], needs_scope=True)
    assert inspect_first(call,"The delivery is for INV-D01, not INV-D07.")["delivery"]["action"] == "explanation"
    assert inspect_first(call,"The deposit is not for INV-D01. Check the payment on INV-D07.")["payment"]["action"] == "allocate"
    with sqlite3.connect(path) as db:
        assert not db.execute("SELECT 1 FROM payment_allocation UNION ALL SELECT 1 FROM payment_ledger").fetchall()


def test_competing_payments_and_unlinked_amount_are_read_only(desk):
    call, dbpath = desk
    for kind in ("invoice", "transfer", "remittance"):
        call("/imports", export(kind, "D08"))
        if kind != "invoice":
            call("/imports", export(kind, "D08", 1))
    f = inspect_first(call, "Which transfer belongs to INV-D08?", needs_scope)["payment"]
    assert f["action"] is None and f["outcome"] == "Competing transfers" and len(f["transfers"]) == 2
    for kind in ("invoice", "transfer"):
        call("/imports", export(kind, "D09"))
    f = inspect_first(call, "Check the deposit on INV-D09.")["payment"]
    assert f["action"] == "request" and "transfer-D09-wire@1" in f["sources"]
    assert "D09-wire" in f["reason"] and "transfer-D08-wire@1" not in f["sources"]
    with sqlite3.connect(dbpath) as db:
        assert not db.execute("SELECT 1 FROM payment_allocation UNION ALL SELECT 1 FROM payment_ledger").fetchall()


def test_verified_reply_shows_remittance_for_an_existing_provisional_payment(desk):
    call, path = desk
    for adapter in ("invoice", "remittance", "transfer"):
        call("/imports", export(adapter, "D07"))
    initial = "For INV-D07 check payment references BANK-D07-wire or UNKNOWN."
    receipt = event(call, initial)
    case = "/cases/" + receipt["case_id"]
    assert drain()
    claim = dict(category="payment", invoice="INV-D07", span=initial)
    split = submit(call, case, receipt["receipt_id"], [claim])
    assert split["issues"][0]["provisional"]
    event(call, "I verified the payment reference BANK-D07-wire for INV-D07.", thread_ref=receipt["case_id"])
    assert drain()
    view = call(case)
    inspection = view["runs"][-1]["result"]["inspection"]
    assert inspection["reply_category"] == "payment"
    assert inspection["payment"]["outcome"] == "Reference verified" and "remittance-D07-wireadv@1" in inspection["refs"]
    assert view["issues"][0]["provisional"] and not view["decisions"]
    confirmed = submit(call, case, receipt["receipt_id"], [dict(claim, reference="BANK-D07-wire")])
    assert not confirmed["issues"][0]["provisional"] and len(call(case)["issues"]) == 1
    with sqlite3.connect(path) as db:
        assert not db.execute("SELECT 1 FROM payment_ledger").fetchall()


def test_payment_inspection_reconciles_named_bank_reference(desk):
    call, dbpath = desk
    for kind in ("invoice", "transfer", "remittance"):
        call("/imports", export(kind, "D07"))
    call("/imports", export("transfer", "D09"))
    def inspect(ref):
        return inspect_first(call, f"Check the deposit with bank reference {ref} for invoice INV-D07.")["payment"]
    for ref in ("BANK-D09-wire", "BANK-unknown-123", "BANK-D07-wire and BANK-D09-wire"):
        f = inspect(ref)
        assert (f["action"], f["owner"]) == ("request", "finance") and "amount_sen" not in f["effect"]
        assert "remittance" in f["reason"]
        if "D09" in ref:
            assert "transfer-D09-wire@1" in f["sources"]
    assert inspect("bank-d07-wire")["action"] == "allocate"
    for label in ('bank reference "BANK-unknown-123"', 'payment reference BANK-unknown-123',
                  'transfer reference: “BANK-D07-wire/other”', 'wire ref #NOT-IN-IMPORTS',
                  'payment references "BANK-D07-wire" and "UNLISTED"',
                  'bank refs BANK-D07-wire, UNKNOWN-24',
                  'payment references BANK-D07-wire or UNKNOWN', 'payment references UNKNOWN or BANK-D07-wire',
                  'payment references BANK-D07-wire, other', 'bank references BANK-D07-wire / UNKNOWN',
                  'payment reference BANK-D07-wire and/or UNKNOWN'):
        finding = inspect_first(call, f"Check the deposit with {label} for INV-D07.")["payment"]
        assert (finding["action"], finding["owner"]) == ("request", "finance")
        assert "transfer_id" not in finding["effect"]
        if 'UNKNOWN' in label:
            assert 'UNKNOWN' in finding["reason"]
    matched = inspect_first(call, 'Check payment reference "bank-d07-wire" for INV-D07.')["payment"]
    assert matched["effect"]["transfer_id"] == "D07-wire"
    for continuation in ("and confirm whether it covers", ", please check the balance on", "and could you verify"):
        matched = inspect_first(call, f"Check payment reference BANK-D07-wire {continuation} INV-D07.")["payment"]
        assert matched["action"] == "allocate" and matched["effect"]["transfer_id"] == "D07-wire"
    for phrase in ("The payment on INV-D07 was not BANK-D07-wire.",
                   "For INV-D07, don’t use the bank reference ‘bank-d07-wire’.",
                   "For INV-D07, 'BANK-D07-wire' was the wrong transfer.",
                   "For INV-D07, do not use payment reference BANK-D07-wire or ADV-D07-wire."):
        held = inspect_first(call, phrase)["payment"]
        assert (held["action"], held["owner"]) == ("request", "finance")
        assert "did not confirm" in held["reason"] and "transfer_id" not in held["effect"]
    # A fresh lookup from another complaint cannot override those withdrawals.
    held = inspect("BANK-D07-wire")
    assert (held["action"], held["owner"]) == ("request", "finance")
    with sqlite3.connect(dbpath) as db:
        assert not db.execute("SELECT 1 FROM payment_allocation UNION ALL SELECT 1 FROM payment_ledger").fetchall()


def test_compound_preview_and_verified_posted_credit(desk):
    call, dbpath = desk
    for kind in ("invoice", "dispatch", "receipt", "fulfillment", "agreement", "transfer", "remittance"):
        call("/imports", export(kind, "D10"))
    part = inspect_first(call, "The delivery is short and the price is wrong and we paid INV-D10.")
    for category in ("delivery", "payment", "price"):
        assert part[category]["sources"] and part[category]["action"] not in ("allocate", "credit")
    assert "after any credit posts" in part["payment"]["reason"]
    question = "Has the shortage credit posted for INV-D10?"
    assert inspect_first(call, question)["delivery"]["action"] == "credit"
    call("/imports", export("approval", "D10"))
    assert inspect_first(call, question)["delivery"]["action"] is None
    call("/imports", export("billing_completion", "D10"))
    finding = inspect_first(call, question)["delivery"]
    assert finding["action"] == "explanation" and finding["balance_sen"] == 80000
    assert {"approval-D10-stage@1", "billing_completion-D10-credit@1"} <= set(finding["sources"])
    with sqlite3.connect(dbpath) as db:
        assert not db.execute("SELECT 1 FROM remedy UNION ALL SELECT 1 FROM credit_entry").fetchall()


def test_lease_timeout_and_new_evidence(desk,monkeypatch):
    call,path=desk
    r=event(call,"Only forty arrived. Invoice INV-D01.")
    case="/cases/"+r["case_id"]
    msg=r["receipt_id"]
    def retry():
        return call(case+"/runs",dict(expected_revision=call(case)["facts_revision"],message=msg),202)
    async def changed(context):
        # No write lock spans an interpreter call. Another process commits a source.
        call("/imports",{**export("invoice"),"case_id":r["case_id"]})
        return await fixed(context)
    assert drain(changed)
    view=call(case)
    failed=next(run for run in view["runs"] if run["operation"]=="interpret")
    assert failed["result"] is None and "Evidence changed" in failed["error"]
    assert any(run["operation"]=="check_sources" and run["facts_revision"]==view["facts_revision"] for run in view["runs"])
    assert retry()==retry()
    async def slow(context):
        await asyncio.sleep(1)
    monkeypatch.setattr(runs,"DEADLINE",.04)
    assert drain(slow)
    failed = call(case)["runs"][-1]
    assert failed["trace"]["failure"] == "deadline"
    assert failed["result"] is None and "ran out of time" in failed["error"]
    monkeypatch.setattr(runs,"DEADLINE",25)
    retry()
    engine=engine_for_demo()
    try:
        job=runs.claim(engine,"lost-worker")
        assert job and not runs.claim(engine,"other-worker")
        with sqlite3.connect(path) as db:
            db.execute("UPDATE run SET deadline=0 WHERE lease='lost-worker'")
        assert not drain()
        assert call(case)["runs"][-1]["status"]=="interrupted"
        retry()
        assert drain()
        assert call(case)["runs"][-1]["result"]["operation"]=="inspect_delivery"
    finally:
        engine.dispose()


def test_agent_can_wait_for_a_slow_model_without_a_second_call(desk, monkeypatch):
    call, _ = desk
    monkeypatch.setenv("DESK_ROUTER", "openai")
    call("/imports", export("invoice"))
    case = "/cases/" + event(call, "Only forty arrived. Invoice INV-D01.")["case_id"]
    requests = []

    def slow_model(request):
        requests.append(request)
        limits = request.extensions["timeout"]
        if limits["read"] < 20:
            raise httpx.ReadTimeout("slow model", request=request)
        return httpx.Response(200, json={
            "model": MODEL, "id": "synthetic", "status": "completed",
            "output": [{"type": "function_call", "name": "inspect_delivery",
                        "id": "test", "call_id": "call",
                        "arguments": json.dumps({"clause": 0, "handle": "INV-D01"})}]})

    def client(**options):
        assert options["max_retries"] == 0
        return AsyncOpenAI(api_key="synthetic-test", **options,
                           http_client=httpx.AsyncClient(transport=httpx.MockTransport(slow_model)))

    monkeypatch.setattr("openai.AsyncOpenAI", client)
    assert drain() and not drain()
    assert len(requests) == 1
    limits = requests[0].extensions["timeout"]
    assert limits["connect"] == 12 and 30 <= limits["read"] < runs.DEADLINE
    assert call(case)["runs"][-1]["status"] == "completed"


def test_provider_timeout_is_safe_and_not_retried(desk,monkeypatch):
    call,_=desk
    monkeypatch.setenv("DESK_ROUTER","openai")
    case="/cases/"+event(call,"Only forty arrived. Invoice INV-D01.")["case_id"]
    attempts=[]
    def timeout(request):
        attempts.append(1)
        raise httpx.ReadTimeout("private request details",request=request)
    async def sdk(context):
        async with AsyncOpenAI(api_key="synthetic-test",max_retries=0,
                http_client=httpx.AsyncClient(transport=httpx.MockTransport(timeout))) as client:
            return await responses(context,client)
    assert drain(sdk) and not drain(sdk)
    run=call(case)["runs"][-1]
    assert len(attempts)==1 and run["trace"]["failure"]=="timeout"
    assert run["status"]=="failed" and run["result"] is None
    assert "private" not in run["error"] and "Retry" in run["error"]


@pytest.mark.parametrize("sender,effort", [
    ("billing", "none"), ("sales", "none"), ("warehouse", "none"), ("customer", "low"),
])
def test_follow_up_requires_a_complete_tool_call(sender, effort):
    context = dict(text="Both components posted on one credit memo.", sender=sender,
                   reply="Thread follow-up", shortlist={"candidates": []})
    attempts = []

    def reply(request):
        wire = json.loads(request.content)
        assert wire["reasoning"] == {"effort": effort}
        assert {t["name"] for t in wire["tools"]} == set(OPERATIONS)
        assert wire["max_output_tokens"] == 900 and wire["tool_choice"] == "required"
        attempts.append(1)
        body = dict(id="synthetic", model=MODEL, status="completed", output=[
            dict(type="function_call", name="check_reply", id="test", call_id="call",
                 arguments=json.dumps(dict(claims=[], answer_clause=0)))])
        if len(attempts) == 2:
            body.update(status="incomplete", incomplete_details={"reason":"max_output_tokens"})
        return httpx.Response(200, json=body)

    async def exercise():
        async with AsyncOpenAI(api_key="synthetic-test", max_retries=0,
                http_client=httpx.AsyncClient(transport=httpx.MockTransport(reply))) as client:
            op, args, trace = await responses(context, client)
            assert op == "check_reply" and args["answer_span"] == context["text"]
            assert trace["reasoning_effort"] == effort
            op, args, trace = await responses(context, client)
            assert not op and not args and trace["failure"] == "output_limit"

    asyncio.run(exercise())
    assert len(attempts) == 2


def test_responses_sdk_contract_and_invalid_output(desk,monkeypatch):
    call,_=desk
    monkeypatch.setenv("DESK_ROUTER","openai")
    call("/imports",export("invoice"))
    r=event(call,"Our boxes arrived short. Invoice INV-D01.")
    case="/cases/"+r["case_id"]
    invoked=[]
    def transport(request):
        wire=json.loads(request.content)
        assert request.url.path=="/v1/responses"
        assert wire["model"]==MODEL and wire["reasoning"]=={"effort":"low"}
        assert wire["tool_choice"]=="required" and not wire["parallel_tool_calls"]
        assert wire["max_output_tokens"]==900 and wire["store"] is False
        assert {t["name"] for t in wire["tools"]} == set(OPERATIONS) - {"check_reply"}
        assert all(t["strict"] for t in wire["tools"])
        fields=next(t for t in wire["tools"] if t["name"]=="inspect_delivery")["parameters"]["properties"]
        assert fields["handle"]["enum"] == ["INV-D01",None]
        assert (fields["clause"]["minimum"], fields["clause"]["maximum"]) == (0,1)
        snapshot=call(case)["runs"][-1]
        assert snapshot["status"]=="running" and snapshot["shortlist"]["candidates"][0]["handle"]=="INV-D01"
        invoked.append(1)
        assert json.loads(wire["input"])["clauses"]["0"] == "Our boxes arrived short."
        clause = 0 if len(invoked)!=2 else 99
        handle = "INV-foreign" if len(invoked)==3 else "INV-D01"
        args=dict(clause=clause,handle=handle)
        return httpx.Response(200,json=dict(id="resp_synthetic",model="synthetic-returned-model",status="completed",
            usage=dict(input_tokens=31,output_tokens=17,total_tokens=48),output=[
                dict(type="function_call",name="inspect_delivery",id="test",call_id="call",
                     arguments=json.dumps(args))]))
    async def sdk(context):
        async with AsyncOpenAI(api_key="synthetic-test",max_retries=0,timeout=12,
            http_client=httpx.AsyncClient(transport=httpx.MockTransport(transport))) as client:
            return await responses(context,client)
    for n in range(3):
        if n:
            call(case+"/runs",dict(expected_revision=call(case)["facts_revision"],message=r["receipt_id"]),202)
        assert drain(sdk) and not drain()
        run=call(case)["runs"][-1]
        assert run["trace"]["model"]=="synthetic-returned-model"
        assert [run["trace"][k] for k in ("prompt","schema","input_tokens","output_tokens","response_id")]==[
            "routing/4","issues/4",31,17,"resp_synthetic"]
        assert (run["result"] is not None)==(n==0)
        if n==0:
            assert run["result"]["inspection"]["findings"][0]["boxes"]==50
            assert call(case+"/sources/invoice-D01-bill@1")["raw_row"].startswith("invoice-D01-bill,")
            call(case+"/sources/invoice-D03-bill@1",status=404)
    assert len(invoked)==3
