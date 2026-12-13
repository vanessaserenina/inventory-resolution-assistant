"""Single-process AI workspace with temporary, isolated browser sessions."""
import asyncio
import json
import os
import secrets
import sqlite3
import tempfile
import time
from contextlib import closing
from dataclasses import dataclass, field
from datetime import UTC, datetime
from importlib import import_module
from pathlib import Path
from threading import Lock

import uvicorn
from fastapi import Request
from fastapi.responses import JSONResponse
from sqlalchemy import create_engine
from sqlalchemy.pool import StaticPool

from desk.rechecks import drain_one
from desk.routing import AgentLimit, InvalidRoute, responses
from desk.runs import process
from phase10.release import workspace


IDLE_SECONDS = 30 * 60
MAX_VISITORS = 40
COOKIE = "__Host-fern"
VISIT_LIMIT = 10
DAILY_LIMIT = 100


class AgentBudget:
    def __init__(self):
        self.lock = Lock()
        self.day = None
        self.calls = 0

    def reserve(self, visit):
        # Different visitors settle in different threads. Count failed attempts
        # too, since a timeout can occur after the provider accepts a request.
        with self.lock:
            today = datetime.now(UTC).date()
            if self.day != today:
                self.day, self.calls = today, 0
            if visit.calls >= VISIT_LIMIT:
                raise AgentLimit("This visit has reached its AI limit")
            if self.calls >= DAILY_LIMIT:
                raise AgentLimit("Daily AI limit reached until midnight UTC")
            visit.calls += 1
            self.calls += 1


@dataclass
class Visit:
    template: Path
    budget: AgentBudget
    calls: int = 0
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    touched: float = field(default_factory=time.monotonic)
    writes: int = 0

    def __post_init__(self):
        # Never use a client-supplied value as a database name or filesystem path.
        self.engine = create_engine("sqlite://", poolclass=StaticPool,
                                    connect_args={"check_same_thread": False})
        with closing(sqlite3.connect(self.template)) as source, self.engine.connect() as db:
            source.backup(db.connection.driver_connection)
            db.exec_driver_sql("PRAGMA foreign_keys=ON")
            db.exec_driver_sql("PRAGMA recursive_triggers=ON")
            db.exec_driver_sql("PRAGMA max_page_count=1536")

    async def interpret(self, context):
        if len(json.dumps(context)) > 12000:
            raise InvalidRoute("Message and matches are too long for AI review")
        self.budget.reserve(self)
        return await responses(context)

    def settle(self):
        while drain_one(self.engine) or asyncio.run(process(self.engine, "public", self.interpret)):
            pass


def create_app(folder):
    if not os.getenv("OPENAI_API_KEY", "").strip():
        raise RuntimeError("Set OPENAI_API_KEY on the server before starting the public workspace.")
    # The SDK loads the Responses types lazily. Do that work before the first
    # case starts its 25-second lease, without opening a connection or billing a call.
    start = time.monotonic()
    import_module("openai.resources.responses")
    print(f"agent_preload_ms={round((time.monotonic()-start)*1000)}", flush=True)
    os.environ.update(DESK_GUIDED="1", DESK_ROUTER="openai")
    workspace(folder, 1)
    template = folder / "round-1.sqlite3"
    from desk.api import app, connection

    visits = {}
    budget = AgentBudget()

    def isolated(request: Request):
        with request.state.visit.engine.begin() as db:
            yield db

    app.dependency_overrides[connection] = isolated

    def expire():
        cutoff = time.monotonic() - IDLE_SECONDS
        for key, visit in list(visits.items()):
            if visit.touched < cutoff and not visit.lock.locked():
                visits.pop(key).engine.dispose()

    @app.middleware("http")
    async def public_demo(request, call_next):
        path = request.url.path
        if path == "/healthz":
            expire()
            return JSONResponse({"status": "ok"})
        if path == "/" or path.startswith("/assets/"):
            return await call_next(request)
        if path in ("/docs", "/redoc", "/openapi.json"):
            return JSONResponse({}, 404)

        write = request.method not in ("GET", "HEAD")
        if write:
            size = request.headers.get("content-length", "")
            if not size.isdecimal() or len(size) > 6 or int(size) > 65536:
                return JSONResponse({"detail": "Use a sample smaller than 64 KB."}, 413)
            if request.headers.get("sec-fetch-site") == "cross-site":
                return JSONResponse({"detail": "Open the demo directly."}, 403)

        expire()
        key = request.cookies.get(COOKIE)
        starting = path == "/session" and request.method == "POST"
        if key not in visits:
            if not starting:
                return JSONResponse({"detail": "Session expired. Reload to start again."}, 401)
            if len(visits) >= MAX_VISITORS:
                return JSONResponse({"detail": "All demo sessions are busy. Try again later."}, 503)
            key = secrets.token_urlsafe(32)
            visits[key] = Visit(template, budget)

        visit = visits[key]
        async with visit.lock:
            visit.touched = time.monotonic()
            request.state.visit = visit
            request.state.ai_remaining = max(0, VISIT_LIMIT - visit.calls)
            if write:
                if visit.writes >= 250:
                    return JSONResponse({"detail": "Demo limit reached. Open a fresh browser session."}, 429)
                visit.writes += 1
            response = await call_next(request)
            if write and response.status_code < 400:
                await asyncio.to_thread(visit.settle)
            if starting:
                response.set_cookie(COOKIE, key, httponly=True, secure=True, samesite="strict")
            response.headers["Cache-Control"] = "private, no-store"
            return response

    return app


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as directory:
        uvicorn.run(create_app(Path(directory)), host=os.getenv("DEMO_BIND", "127.0.0.1"),
                    port=int(os.getenv("PORT", "8200")), access_log=False, limit_concurrency=64)
