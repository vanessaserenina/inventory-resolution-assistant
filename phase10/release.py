"""Run one judging desk and worker. Numbered rounds each own a persistent SQLite file."""
import argparse
import base64
import hmac
import os
import sqlite3
import tempfile
from contextlib import closing
from pathlib import Path
from threading import Event, Thread

import uvicorn
from alembic import command
from alembic.config import Config
from starlette.responses import PlainTextResponse

from desk.db import ROOT, engine_for_demo
from desk.seed import seed
from desk.worker import run
from phase10.fixtures import prepare


def workspace(folder, number):
    database = folder / f"round-{number}.sqlite3"
    config = Config(str(ROOT / "alembic.ini"))
    if database.exists():
        os.environ["DESK_DB"] = str(database)
        command.upgrade(config, "head")
        return
    # Publish the round only after every source and the independent checkpoint commit.
    with tempfile.TemporaryDirectory(dir=folder) as staging:
        staged = Path(staging) / database.name
        os.environ["DESK_DB"] = str(staged)
        command.upgrade(config, "head")
        seed()
        engine = engine_for_demo()
        try:
            prepare(engine)
        finally:
            engine.dispose()
        staged.replace(database)
    os.environ["DESK_DB"] = str(database)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--round", type=int, default=1, help="An unused positive number starts fresh.")
    parser.add_argument("--port", type=int, default=int(os.getenv("PORT", "8100")))
    parser.add_argument("--host", default="127.0.0.1")
    args = parser.parse_args()
    if args.round < 1:
        parser.error("Choose a positive round number.")
    if not (ROOT / "frontend/dist/index.html").is_file():
        parser.error("Build the frontend first with npm --prefix frontend run build.")
    if os.getenv("DESK_ROUTER", "fixed") not in ("fixed", "openai"):
        parser.error("DESK_ROUTER must be fixed or openai.")
    if os.getenv("DESK_ROUTER") == "openai" and not os.getenv("OPENAI_API_KEY"):
        parser.error("Hosted interpretation requires OPENAI_API_KEY on the server.")
    password_file = os.getenv("DESK_JUDGE_PASSWORD_FILE")
    if password_file:
        password = Path(password_file).read_text(encoding="utf-8").strip()
        if len(password) < 16:
            parser.error("Use a judging password of at least 16 characters.")
        expected = b"Basic " + base64.b64encode(("judge:" + password).encode())
    folder = Path(os.getenv("DESK_JUDGE_STORAGE", ROOT / ".demo/judging")).resolve()
    folder.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(folder / "service.lock.sqlite3", timeout=0)) as lock:
        try:
            lock.execute("BEGIN EXCLUSIVE")
        except sqlite3.OperationalError:
            parser.error("The judging storage is busy. Stop the previous service before switching rounds.")
        workspace(folder, args.round)
        os.environ["DESK_JUDGING"] = "1"
        from desk.api import app
        if password_file:
            @app.middleware("http")
            async def judge_access(request, call_next):
                supplied = request.headers.get("authorization", "").encode("latin-1")
                if not hmac.compare_digest(supplied, expected):
                    return PlainTextResponse("Judge sign-in required.", status_code=401,
                                             headers={"WWW-Authenticate": 'Basic realm="Synthetic judging desk"'})
                return await call_next(request)
        server = uvicorn.Server(uvicorn.Config(app, host=args.host, port=args.port, access_log=False))
        stopped = Event()

        def worker():
            try:
                run(stopped)
            finally:
                server.should_exit = True

        thread = Thread(target=worker, name="judging-worker")
        thread.start()
        try:
            server.run()
        finally:
            stopped.set()
            thread.join()


if __name__ == "__main__":
    main()
