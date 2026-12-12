"""Exercise the public app without a network connection or a billable call."""
import os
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


def verify(folder, provider):
    with patch.dict(os.environ, OPENAI_API_KEY=" "):
        try:
            public.create_app(folder)
        except RuntimeError as exc:
            assert "OPENAI_API_KEY" in str(exc)
        else:
            raise AssertionError("Missing server key accepted")
    app = public.create_app(folder)
    first, second = [TestClient(app, base_url="https://demo.test") for _ in range(2)]
    assert first.get("/healthz").status_code == 200
    assert first.post("/session", headers={"Sec-Fetch-Site": "cross-site"}).status_code == 403
    assert first.post("/session", content=b"x" * 65537).status_code == 413
    demo = first.post("/session", json={}).json()["demo"]
    assert demo["router"] == "openai" and demo["remaining"] == 10
    assert demo["cases"] == []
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
    assert "private" not in failed["error"] and provider.await_count == 2
    assert first.post("/session", json={}).json()["demo"]["remaining"] == 9
    resumed = first.get("/cases/" + case)
    assert resumed.status_code == 200 and "no-store" in resumed.headers["cache-control"]
    run = resumed.json()["runs"][-1]
    assert run["variant"] == "openai" and run["status"] == "completed"
    assert run["result"]["operation"] == "refer_to_clerk"
    with patch.object(public, "VISIT_LIMIT", 1):
        limited = first.post("/inbox/events", json={**opening, "message_id": "second"}).json()["case_id"]
        dashboard = first.post("/session", json={}).json()["demo"]
        assert len(dashboard["cases"]) == 2 and set(dashboard["cases"]) == {case, limited}
        assert dashboard["active"] == case
        assert "limit" in first.get("/cases/" + limited).json()["runs"][-1]["error"]
        assert provider.await_count == 2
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
