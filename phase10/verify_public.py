"""Exercise the public app without a network connection or a billable call."""
import os
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient

from phase10 import public


def verify_budget():
    budget = public.AgentBudget()
    visitors = [SimpleNamespace(calls=0) for _ in range(20)]

    def attempt(visit):
        try:
            budget.reserve(visit)
            return 1
        except public.InvalidRoute:
            return 0

    with ThreadPoolExecutor(max_workers=12) as pool:
        assert sum(pool.map(attempt, [visitors[0]] * 15)) == 10
        assert sum(pool.map(attempt, visitors[1:] * 10)) == 90
    budget.day = date.min
    assert not attempt(visitors[0])
    assert attempt(SimpleNamespace(calls=0)) and budget.calls == 1


def verify_draft(client, case):
    path = "/cases/" + case
    revision = client.get(path).json()["facts_revision"]
    updates = path + "/updates"
    proposal = client.post(updates, json=dict(kind="interim", expected_revision=revision)).json()

    def token(item):
        return dict(expected_revision=revision, digest=item["digest"], version=item["version"])

    for invalid in ("  ", "a" * 8001):
        assert client.patch(updates, json=dict(**token(proposal), text=invalid)).status_code == 422
    edited = client.patch(updates, json=dict(**token(proposal), text="First edit")).json()
    text = "Thank you.\nWe are checking your invoice."
    final = client.patch(updates, json=dict(**token(edited), text=text)).json()
    assert final["preview"]["original_digest"] == proposal["digest"]
    assert client.get(path).json()["updates"] == []
    decisions = "/proposals/" + proposal["id"] + "/decisions"
    for item in (proposal, edited):
        stale = dict(**token(item), decision="approve", request_key="old-message")
        assert client.post(decisions, json=stale).status_code == 409
    decision = dict(**token(final), decision="approve", request_key="customer-message")
    for _ in range(2):
        assert client.post(decisions, json=decision).status_code == 200
    [sent] = client.get(path).json()["updates"]
    assert sent["preview"]["text"] == text
    print("PASS edited draft, stale version rejection and exactly-once simulated send")


def verify(folder, provider):
    with patch.dict(os.environ, OPENAI_API_KEY=" "):
        try:
            public.create_app(folder)
        except RuntimeError as exc:
            assert "OPENAI_API_KEY" in str(exc)
        else:
            raise AssertionError("Missing server key accepted")
    app = public.create_app(folder)
    assert "openai.resources.responses" in sys.modules
    first, second = [TestClient(app, base_url="https://demo.test") for _ in range(2)]
    assert first.get("/healthz").status_code == 200
    assert first.post("/session", headers={"Sec-Fetch-Site": "cross-site"}).status_code == 403
    assert first.post("/session", content=b"x" * 65537).status_code == 413
    demo = first.post("/session", json={}).json()["demo"]
    assert demo["router"] == "openai" and demo["remaining"] == 10
    assert demo["cases"] == []
    entries = demo["catalogue"]
    assert len(entries) == len({row["invoice"] for row in entries}) == 10
    assert entries[0]["message"] == demo["opening"]
    assert all(row["invoice"] in row["message"] for row in entries)
    assert provider.await_count == 0
    opening = {"message_id": demo["message_id"], "sender": "customer", "text": demo["opening"]}
    case = first.post("/inbox/events", json=opening).json()["case_id"]
    assert first.post("/inbox/events", json=opening).status_code == 200
    assert provider.await_count == 1
    assert second.get("/cases/" + case).status_code == 401
    other_demo = second.post("/session", json={}).json()["demo"]
    assert other_demo["remaining"] == 10 and other_demo["cases"] == []
    assert second.cookies[public.COOKIE] != first.cookies[public.COOKIE]
    assert second.get("/cases/" + case).status_code == 404
    provider.side_effect = TimeoutError("private provider details")
    other = second.post("/inbox/events", json=opening).json()["case_id"]
    failed = second.get("/cases/" + other).json()["runs"][-1]
    assert failed["status"] == "failed" and not failed["result"]
    assert failed["trace"]["failure"] == "timeout"
    assert "private" not in failed["error"] and provider.await_count == 2
    path = "/cases/" + other
    snapshot = second.get(path).json()
    assert snapshot["ai_remaining"] == 9
    retry = dict(expected_revision=snapshot["facts_revision"], message=failed["message"], previous_run=failed["id"])
    provider.side_effect = None
    retried = second.post(path + "/runs", json=retry)
    assert retried.status_code == 202
    # Even a duplicate request that arrives after completion reuses the same result.
    assert second.post(path + "/runs", json=retry).json() == retried.json()
    recovered = second.get(path).json()
    assert recovered["messages"] == snapshot["messages"] and not recovered["decisions"]
    assert recovered["ai_remaining"] == 8 and provider.await_count == 3
    assert recovered["runs"][-1]["status"] == "completed"
    assert recovered["runs"][-1]["id"] == retried.json()["run_id"]
    assert len(recovered["runs"]) == len(snapshot["runs"]) + 1
    print("PASS timeout recovery, saved message and duplicate retry protection")
    assert first.post("/session", json={}).json()["demo"]["remaining"] == 9
    resumed = first.get("/cases/" + case)
    assert resumed.status_code == 200 and "no-store" in resumed.headers["cache-control"]
    run = resumed.json()["runs"][-1]
    assert run["variant"] == "openai" and run["status"] == "completed"
    assert run["result"]["operation"] == "refer_to_clerk"
    verify_draft(first, case)
    with patch.object(public, "VISIT_LIMIT", 1):
        limited = first.post("/inbox/events", json={**opening, "message_id": "second"}).json()["case_id"]
        dashboard = first.post("/session", json={}).json()["demo"]
        assert len(dashboard["cases"]) == 2 and set(dashboard["cases"]) == {case, limited}
        assert dashboard["active"] == case
        refused = first.get("/cases/" + limited).json()["runs"][-1]
        assert "limit" in refused["error"] and refused["trace"]["failure"] == "limit"
        assert provider.await_count == 3
    from desk.routing import fixed
    with TestClient(app, base_url="https://demo.test") as visitor:
        visitor.post("/session", json={})
        provider.side_effect = fixed
        for row in entries:
            message = dict(message_id=row["invoice"], sender="customer", text=row["message"])
            case_id = visitor.post("/inbox/events", json=message).json()["case_id"]
            item = visitor.get("/cases/" + case_id).json()
            run = item["runs"][0]
            assert run["status"] == "completed", run["error"]
            assert run["shortlist"]["candidates"][0]["handle"] == row["invoice"]
            assert run["result"]["claims"] and all(
                claim["handle"] == row["invoice"] for claim in run["result"]["claims"])
            records = {r["kind"]: r for r in item["records"]}
            assert records["invoice"]["invoice"] == row["invoice"]
            assert int(records["invoice"]["billed_boxes"]) == row["billed"]
            assert int(records["invoice"]["unit_sen"]) == row["unit_sen"]
            if row["transfer_sen"]:
                assert int(records["transfer"]["received_sen"]) == row["transfer_sen"]
            if "receipt" in records:
                original = visitor.get(f"/cases/{case_id}/sources/" + records["receipt"]["ref"]).json()
                assert int(original["body"]["accepted_boxes"]) == row["signed"]
        assert len(visitor.post("/session", json={}).json()["demo"]["cases"]) == 10
    print("PASS ten distinct invoices and case records")
    public.MAX_VISITORS = 2
    second.cookies.clear()
    assert second.post("/session", json={}).status_code == 503
    public.IDLE_SECONDS = 0
    assert first.get("/cases/" + case).status_code == 401
    assert second.post("/session", json={}).status_code == 200
    print("PASS AI routing, failure, budgets, session isolation, reload, capacity and expiry")


if __name__ == "__main__":
    verify_budget()
    mock = AsyncMock(return_value=("refer_to_clerk", dict(claims=[], additional=[], answer_span=None), {}))
    with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, OPENAI_API_KEY="test-only"), \
            patch.object(public, "responses", mock):
        verify(Path(directory), mock)
