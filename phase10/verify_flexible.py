"""Run separately with pytest. The controlled tool substitute never calls a provider."""
import json
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from phase10 import public
from phase10.fixtures import catalogue

EXAMPLES = json.loads(Path(__file__).with_name("messages.json").read_text(encoding="utf-8"))
CATEGORIES = dict(d="delivery", p="price", m="payment")


def matrix():
    variants = [
        ("dpm", "40 arrived at RM20 each and we paid 800", "Paid 800 already. Where are ten tins and our RM20 rate?"),
        ("d", "Four missing from the box count", "Our dock got just 28 of 32"),
        ("p", "I understood it was thirty each", "Can you check the RM30 quote?"),
        ("m", "Sent 720 already", "Is my full transfer of RM720 showing?"),
        ("dp", "Four short and the quote was RM19", "19 each was the deal. Only 41 came"),
        ("md", "Transferred 630 but ten are missing", "70 arrived. Did you get the RM630?"),
        ("d", "The receipt should say 23", "We didn't sign for all 25"),
        ("m", "Did the 500 go through?", "What's left after our RM500 deposit?"),
        ("m", "Find our wire BANK-D20-wire", "Please check the reference BANK-D20-wire"),
        ("pm", "Paid 700 at 7 per item", "RM7 was agreed. Is our 700 credited?"),
    ]
    for row, (keys, a, b) in zip(catalogue(), variants, strict=True):
        invoice = row["invoice"]
        other = ("m", "Can you trace our payment?") if "m" not in keys else (
            ("p", "Could you verify the quoted price?") if "p" not in keys else ("d", "How many arrived?"))
        for categories, text in [(keys, row["message"]), (keys, f"{invoice}, {a}"), (keys, f"{b} ({invoice.lower()})"),
                                 (other[0], f"{other[1]} {invoice}"), ("d", f"Only 3 arrived on {invoice}."),
                                 ("dp", f"{invoice} seems short. Can you also check the rate?")]:
            yield invoice, categories, text


@pytest.fixture(scope="module")
def service(tmp_path_factory):
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("OPENAI_API_KEY", "test-only")
        app = public.create_app(tmp_path_factory.mktemp("simulation"))
        # Each simulated visit gets a fresh budget so the matrix spans more than
        # one process-day. verify_public exercises the actual shared counter.
        reserve = public.AgentBudget.reserve
        def reserve_visit(self, visit):
            return reserve(visit.__dict__.setdefault("test_budget", public.AgentBudget()), visit)
        patch.setattr(public.AgentBudget, "reserve", reserve_visit)
        patch.setattr(public, "responses", None)
        yield app


@pytest.fixture
def client(service, monkeypatch):
    with TestClient(service, base_url="https://demo.test") as visitor:
        # Release the previous test's visit without modifying production limits.
        with monkeypatch.context() as patch:
            patch.setattr(public, "IDLE_SECONDS", 0)
            visitor.get("/healthz").raise_for_status()
        assert visitor.post("/session").status_code == 200
        yield visitor


def open_case(client, text, keys, invoice, *, confirm=True):
    async def tool(context):
        if context["sender"] != "customer":
            return "check_reply", dict(answer_span=context["text"], claims=[], additional=[]), {}
        assert context["text"] == text
        claims = [dict(category=CATEGORIES[k], span=text, handle=invoice) for k in keys]
        op = "clarify_link" if not keys else "propose_issues" if len(keys)>1 else "inspect_"+claims[0]["category"]
        return op, dict(claims=claims, additional=[], answer_span=None), {}

    public.responses = tool
    payload = dict(sender="customer", message_id=uuid4().hex, text=text)
    receipt = client.post("/inbox/events", json=payload).json()
    assert client.post("/inbox/events", json=payload).json() == receipt
    path = "/cases/" + receipt["case_id"]
    item = client.get(path).json()
    assert item["messages"][0]["body"] == text
    result = item["runs"][-1]["result"]
    assert result is not None and not item["replies"], item["runs"][-1]["error"]
    assert [c["category"] for c in result["claims"]] == [CATEGORIES[k] for k in keys]
    if not keys:
        assert result["operation"] == "clarify_link"
        return item
    assert all(c["handle"] == invoice for c in result["claims"])
    bill, = [r for r in item["records"] if r["kind"] == "invoice"]
    assert bill["invoice"] == invoice
    assert all(r.get("invoice", invoice) == invoice and r.get("line", bill["line"]) == bill["line"]
               for r in item["records"])
    if not confirm:
        return item
    reference = next((r["reference"] for r in item["records"] if r["kind"] == "transfer"), None)
    claims = [dict(category=c["category"], span=c["span"], invoice=invoice,
                   **(dict(reference=reference) if c["category"]=="payment"
                      else dict(line=bill["line"], coverage="Whole line"))) for c in result["claims"]]
    client.put(path+"/issues", json=dict(claims=claims, message=receipt["receipt_id"],
               expected_revision=item["facts_revision"], request_key=uuid4().hex)).raise_for_status()
    return client.get(path).json()


def reply(client, item, kind):
    path = "/demo/"+item["id"]+"/samples/"+kind
    response = client.get(path)
    assert response.status_code == 200, (item["replies"], response.text)
    data = response.json()
    record = data["preview"]
    invoice = item["issues"][0]["invoice"]
    assert record["account"] == item["account"] and invoice in data["text"]
    assert record.get("invoice", invoice) == invoice
    assert "line" not in record or record["line"] in {i["line"] for i in item["issues"]}
    decision = dict(expected_revision=item["facts_revision"], message_id=data["message_id"], digest=data["digest"])
    assert client.post(path, json={**decision, "digest":"wrong"}).status_code == 409
    result = client.post(path, json=decision).json()
    assert result["attachments"][0]["status"] == "accepted", result
    assert client.post(path, json=decision).json() == result
    return client.get("/cases/"+item["id"]).json()


def approve(client, item, action):
    path = "/cases/"+item["id"]
    fields = dict(expected_revision=item["facts_revision"])
    if action == "final":
        route = "/updates"
        fields.update(kind="final")
    else:
        findings = [item[k+"_findings"][-1] for k in CATEGORIES.values() if item[k+"_findings"]]
        finding = next(f for f in findings if f["action"] == action)
        route = "/proposals"
        if action == "reconcile":
            route = "/reconciliations"
            fields.update(issues=[finding["bundle_basis"][k] for k in ("delivery","price")], line=finding["line"])
        else:
            fields.update(issue=finding["issue"])
    preview = client.post(path+route, json=fields).json()
    if action in ("credit", "reconcile"):
        body = preview["preview"]
        before = item["ledger"]["balance_sen"]
        effect = body["effect"]
        parts = effect["components"] if action == "reconcile" else [effect["component"]]
        assert body["balance_sen"] == before
        assert sum(part["amount_sen"] for part in parts) == effect["amount_sen"]
        assert body["projected_balance_sen"] == before - effect["amount_sen"]
    decision = dict(expected_revision=item["facts_revision"], request_key=uuid4().hex, decision="approve",
                    version=preview["version"], digest=preview["digest"])
    url = "/proposals/"+preview["id"]+"/decisions"
    result = client.post(url, json=decision)
    result.raise_for_status()
    assert client.post(url, json=decision).json() == result.json()
    updated = client.get(path).json()
    if action in ("credit", "reconcile"):
        assert updated["ledger"] == item["ledger"]
    return updated


@pytest.mark.parametrize("invoice,keys,text", matrix())
def test_catalogue(client, invoice, keys, text):
    item = open_case(client, text, keys, invoice)
    assert len(item["issues"]) == len(keys)
    assert not item["decisions"] and "billing" not in item["replies"]
    for kind, key in [("terms","p"), ("shortage","d"), ("finance","m")]:
        if kind in item["replies"]:
            assert key in keys
            item = reply(client, item, kind)
    assert not item["decisions"]


@pytest.mark.parametrize("index,keys", enumerate(["dpm","dpm","mpd","dpm","p","d","m","dm","",""]))
def test_exact(client, index, keys):
    item = open_case(client, EXAMPLES[index], keys, "INV-D10" if keys else None)
    if not keys:
        assert not item["issues"] and len(item["records"]) != 1
        if index == 9:
            assert not item["records"] and item["runs"][0]["shortlist"]["unknown"] == ["INV-D999"]
        return
    assert client.get("/demo/"+item["id"]+"/samples/billing").status_code == 409
    if "d" in keys:
        assert item["delivery_findings"][-1]["signed"] == 40
        item = reply(client, item, "shortage")
    if "p" in keys:
        item = reply(client, item, "terms")
        assert item["price_findings"][-1]["basis"]["agreed_unit_sen"] == 2000
    if index == 7:
        assert item["payment_findings"][-1]["outcome"] == "Amount differs" and item["final_blocker"]
        return
    if index == 4:
        assert not item["price_findings"][-1]["action"] and item["final_blocker"]
        return
    if "d" in keys:
        item = approve(client, item, "reconcile" if "p" in keys else "credit")
        item = reply(client, item, "billing")
        posted = item["delivery_findings"][-1]["completion"]
        assert posted["posted_sen"] == (40000 if "p" in keys else 24000)
        if "p" in keys:
            assert [p["amount_sen"] for p in posted["components"]] == [24000,16000]
    if "m" in keys:
        item = approve(client, item, "allocate")
        assert item["payment_findings"][-1]["balance_sen"] == (0 if "d" in keys else 40000)
    item = approve(client, item, "final")
    path = "/cases/"+item["id"]
    client.post(path+"/closure", json=dict(expected_revision=item["facts_revision"],
                outcome_reason="Reviewed the supported outcome.")).raise_for_status()
    assert client.get(path).json()["state"] == "Closed"


@pytest.mark.parametrize("number,keys,credit,balance", [
    (13, "d", 6000, None), (14, "p", 9000, None), (15, "m", 0, 0),
    (16, "dp", 21100, None), (17, "dm", 9000, 0), (19, "m", 0, 40000),
    (20, "m", 0, 0), (21, "pm", 10000, 0),
])
def test_settlement(client, number, keys, credit, balance):
    invoice = f"INV-D{number}"
    row = next(r for r in catalogue() if r["invoice"] == invoice)
    item = open_case(client, row["message"], keys, invoice)
    for kind in ("shortage", "terms"):
        if kind in item["replies"]:
            item = reply(client, item, kind)
    if credit:
        before = item["ledger"]["balance_sen"]
        item = approve(client, item, "reconcile" if keys == "dp" else "credit")
        item = reply(client, item, "billing")
        assert item["ledger"]["balance_sen"] == before - credit
        findings = item["delivery_findings"] or item["price_findings"]
        assert findings[-1]["completion"]["posted_sen"] == credit
        assert "billing" not in item["replies"]
    if balance is not None:
        item = approve(client, item, "allocate")
        payment = item["payment_findings"][-1]
        assert payment["balance_sen"] == balance
        assert payment["reminders"] == ("active" if balance else "stopped")
        assert not payment["action"]
    assert not item["final_blocker"]


def test_case_guards(client, service):
    a = open_case(client, "  Check the delivery on INV-D13.  ", "d", "INV-D13")
    b = open_case(client, "Check delivery on INV-D16", "d", "INV-D16")
    assert a["id"] != b["id"]
    path = "/demo/"+a["id"]+"/samples/shortage"
    preview = client.get(path).json()
    decision = dict(expected_revision=b["facts_revision"], message_id=preview["message_id"], digest=preview["digest"])
    assert client.post("/demo/"+b["id"]+"/samples/shortage", json=decision).status_code == 409
    assert client.post("/inbox/events", json={k:preview[k] for k in
        ("message_id","sender","text","attachments","thread_ref")}).status_code == 403
    assert client.get("/cases/"+b["id"]+"/sources/receipt-D13-signed@1").status_code == 404
    assert client.post("/cases/"+b["id"]+"/closure", json=dict(
        expected_revision=b["facts_revision"], outcome_reason="Unsupported")).status_code == 409
    with TestClient(service, base_url="https://demo.test") as other:
        other.post("/session")
        assert other.get(path).status_code == 409
        assert other.get("/cases/"+a["id"]).status_code == 404
    a = reply(client, a, "shortage")
    assert client.get(path).status_code == 409
    assert "shortage" in client.get("/cases/"+b["id"]).json()["replies"]
    a = approve(client, a, "credit")
    a = reply(client, a, "billing")
    again = open_case(client, "Check INV-D13 again", "d", "INV-D13")
    assert a["id"] != again["id"] and len(again["messages"]) == 1
    assert again["delivery_findings"][-1]["action"] != "credit"
    assert not again["replies"]


def customer_message(client, text, item=None):
    from desk.routing import fixed
    public.responses = fixed
    payload = dict(message_id=uuid4().hex, sender="customer", text=text, thread_ref=item["id"] if item else None)
    receipt = client.post("/inbox/events", json=payload).json()
    if item:
        assert receipt["case_id"] == item["id"]
    return client.get("/cases/" + receipt["case_id"]).json()


@pytest.mark.parametrize("message,answer,invoice,category", [
    ("I thought we agreed on RM30 each, but the invoice shows RM35. Could you double-check the price", "INV-D14", "INV-D14", "price"),
    ("Only 28 units arrived. Please check the delivery.", "It's INV-D13.", "INV-D13", "delivery"),
    ("We paid RM500 last week.", "My invoice number is INV-D19", "INV-D19", "payment"),
    ("Check the price on INV-D999", "Sorry, I meant INV-D14.", "INV-D14", "price"),
    ("Check the price for INV-D10 or INV-D14", "INV-D14", "INV-D14", "price"),
])
def test_clarified_invoice(client, message, answer, invoice, category):
    item = customer_message(client, message)
    assert item["clarification"] and not item["issues"]
    updated = customer_message(client, answer, item)
    assert [m["body"] for m in updated["messages"]] == [message, answer]
    run = updated["runs"][-1]
    assert run["message"] == updated["messages"][-1]["id"]
    assert run["result"]["claim_message"] == item["messages"][0]["id"]
    claim, = run["result"]["claims"]
    assert claim["span"] in message and claim["handle"] == invoice and claim["category"] == category
    assert {r["invoice"] for r in updated["records"] if r["kind"] == "invoice"} == {invoice}
    assert not updated["issues"] and not updated["decisions"] and not updated["updates"]


@pytest.mark.parametrize("price_span,expected", [
    ("I was charged for 32.", ["delivery"]),
    ("I was charged for 32 units at RM22 each.", ["delivery", "price"]),
])
def test_billed_quantity_is_not_a_unit_price(client, price_span, expected):
    async def ambiguous_output(context):
        return "propose_issues", dict(claims=[
            dict(category="delivery", span="Only 28 arrived", handle=None),
            dict(category="price", span=price_span, handle=None)], additional=[], answer_span=None), {}
    public.responses = ambiguous_output
    payload = dict(message_id=uuid4().hex, sender="customer", text="Only 28 arrived, " + price_span)
    receipt = client.post("/inbox/events", json=payload).json()
    item = client.get("/cases/" + receipt["case_id"]).json()
    assert [c["category"] for c in item["runs"][-1]["result"]["claims"]] == expected
    assert item["clarification"] and not item["issues"] and not item["decisions"]


def test_clarification_does_not_guess_or_mix_threads(client):
    item = customer_message(client, "Please check the price.")
    other = customer_message(client, "Please check the delivery.")
    for answer in ("Maybe INV-D14", "Not INV-D14", "INV-D10 or INV-D14", "INV-D999"):
        uncertain = customer_message(client, answer, item)
        assert uncertain["clarification"] and not uncertain["issues"] and not uncertain["decisions"]
        assert not uncertain["runs"][-1]["result"]["claims"]
        item = uncertain
    corrected = customer_message(client, "INV-D14", item)
    assert corrected["runs"][-1]["result"]["operation"] == "inspect_price"
    updated = customer_message(client, "INV-D13", other)
    assert updated["runs"][-1]["result"]["operation"] == "inspect_delivery"
    assert updated["runs"][-1]["result"]["claim_message"] == other["messages"][0]["id"]


def test_invoice_then_issue_and_stale_question(client):
    item = customer_message(client, "Something is wrong on INV-D14.")
    path = "/cases/" + item["id"]
    fields = dict(expected_revision=item["facts_revision"], kind="clarification")
    draft = client.post(path + "/updates", json=fields).json()
    assert "unit price" in draft["preview"]["text"] and "INV-D14" in draft["preview"]["text"]
    updated = customer_message(client, "The agreed price was RM30 each.", item)
    result = updated["runs"][-1]["result"]
    assert result["operation"] == "inspect_price" and result["claims"][0]["handle"] == "INV-D14"
    assert result["claims"][0]["span"] in updated["messages"][-1]["body"]
    decision = dict(expected_revision=item["facts_revision"], decision="approve", request_key=uuid4().hex,
                    version=draft["version"], digest=draft["digest"])
    assert client.post("/proposals/" + draft["id"] + "/decisions", json=decision).status_code == 409
    assert not client.get(path).json()["updates"]


def test_clarification_approval_replay_and_incomplete_reference(client):
    item = customer_message(client, "Please check the price.")
    path = "/cases/" + item["id"]
    fields = dict(expected_revision=item["facts_revision"], kind="clarification")
    draft = client.post(path + "/updates", json=fields).json()
    assert "invoice number" in draft["preview"]["text"] and not client.get(path).json()["updates"]
    decision = dict(expected_revision=item["facts_revision"], decision="approve", request_key=uuid4().hex,
                    version=draft["version"], digest=draft["digest"])
    url = "/proposals/" + draft["id"] + "/decisions"
    approved = client.post(url, json=decision)
    approved.raise_for_status()
    assert client.post(url, json=decision).json() == approved.json()
    assert client.post(path + "/updates", json=fields).status_code == 409
    saved = client.get(path).json()
    assert len(saved["updates"]) == 1 and saved["state"] == "Open" and saved["final_blocker"]
    assert not saved["decisions"] and not saved["issues"]
    incomplete = customer_message(client, "INV-D1", saved)
    assert incomplete["clarification"] and not incomplete["records"]
    corrected = customer_message(client, "INV-D14", incomplete)
    assert corrected["runs"][-1]["result"]["claim_message"] == item["messages"][0]["id"]
    assert corrected["runs"][-1]["result"]["operation"] == "inspect_price"


def test_uncertain_and_corrected(client):
    item = open_case(client, "Is it INV-D10 or INV-D14?", "", None)
    assert {r["invoice"] for r in item["records"]} == {"INV-D10", "INV-D14"}
    assert not item["issues"]
    from desk.routing import fixed
    public.responses = fixed
    text = "I meant INV-D14. Please check the price."
    receipt = client.post("/inbox/events", json=dict(sender="customer", text=text, thread_ref=item["id"],
                                                      message_id=uuid4().hex)).json()
    assert receipt["case_id"] == item["id"]
    corrected = client.get("/cases/"+item["id"]).json()
    assert len(corrected["messages"]) == 2
    assert corrected["runs"][-1]["result"]["claims"][0]["handle"] == "INV-D14"


def test_amount_conflict_and_stale_reply(client):
    item = open_case(client, "We paid RM900 for INV-D10", "m", "INV-D10")
    payment = item["payment_findings"][-1]
    assert payment["outcome"] == "Amount differs" and not payment["action"]
    assert item["ledger"]["balance_sen"] == 120000
    case = open_case(client, "Please check the rate on INV-D14", "p", "INV-D14")
    path = "/demo/"+case["id"]+"/samples/terms"
    terms = client.get(path).json()
    from desk.routing import fixed
    public.responses = fixed
    client.post("/inbox/events", json=dict(message_id=uuid4().hex, sender="customer",
                thread_ref=case["id"], text="Please review this price again for INV-D14.")).raise_for_status()
    result = client.post(path, json=dict(expected_revision=case["facts_revision"],
                         message_id=terms["message_id"], digest=terms["digest"]))
    assert result.status_code == 409
    assert all(r["kind"] != "agreement" for r in client.get("/cases/"+case["id"]).json()["records"])


def test_partial_posting_replay(client):
    message = "I sent RM500 for INV-D19"
    case = open_case(client, message, "m", "INV-D19")
    item = approve(client, case, "allocate")
    second = open_case(client, message, "m", "INV-D19")
    assert item["id"] != second["id"]
    assert item["ledger"] == second["ledger"] == dict(applied_sen=50000, credit_sen=0, balance_sen=40000)
    assert second["payment_findings"][-1]["posted_actions"]
    assert second["payment_findings"][-1]["action"] != "allocate"
