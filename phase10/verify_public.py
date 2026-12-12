"""Check two visitors against one public-demo process, without starting a tunnel."""
import tempfile
from pathlib import Path

from fastapi.testclient import TestClient

from phase10 import public


def verify(folder):
    app = public.create_app(folder)
    first, second = [TestClient(app, base_url="https://demo.test") for _ in range(2)]
    assert first.get("/healthz").status_code == 200
    assert first.post("/session", headers={"Sec-Fetch-Site": "cross-site"}).status_code == 403
    assert first.post("/session", content=b"x" * 65537).status_code == 413
    demo = first.post("/session", json={}).json()["demo"]
    assert demo["router"] == "fixed"
    opening = {"message_id": demo["message_id"], "sender": "customer", "text": demo["opening"]}
    case = first.post("/inbox/events", json=opening).json()["case_id"]
    assert second.get("/cases/" + case).status_code == 401
    assert second.post("/session", json={}).status_code == 200
    assert second.cookies[public.COOKIE] != first.cookies[public.COOKIE]
    assert second.get("/cases/" + case).status_code == 404
    assert second.post("/inbox/events", json=opening).status_code == 200
    assert first.post("/session", json={}).status_code == 200
    resumed = first.get("/cases/" + case)
    assert resumed.status_code == 200 and "no-store" in resumed.headers["cache-control"]
    assert resumed.json()["runs"][-1]["status"] == "completed"
    public.MAX_VISITORS = 2
    second.cookies.clear()
    assert second.post("/session", json={}).status_code == 503
    public.IDLE_SECONDS = 0
    assert first.get("/cases/" + case).status_code == 401
    assert second.post("/session", json={}).status_code == 200
    print("PASS public session isolation, reload, request limits, capacity and expiry")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as directory:
        verify(Path(directory))
