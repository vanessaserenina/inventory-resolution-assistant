import json
import os
import shutil
import socket
import sqlite3
import subprocess
import sys
import time
from contextlib import contextmanager
from http.cookiejar import CookieJar
from urllib.error import HTTPError, URLError
from urllib.request import HTTPCookieProcessor, Request, build_opener

import pytest
from sqlalchemy.exc import IntegrityError

from desk.db import ROOT, engine_for_demo
from desk.audit import record_event


def manage(action):
    subprocess.run([sys.executable, "-m", "desk.manage", action], cwd=ROOT, check=True)


@pytest.fixture
def database(tmp_path, monkeypatch):
    path = tmp_path / "test.sqlite3"
    monkeypatch.setenv("DESK_DB", str(path))
    assert not path.exists()
    manage("migrate")
    manage("seed")
    return path


@contextmanager
def processes(url_port):
    commands = [["uvicorn", "desk.api:app", "--host", "127.0.0.1", "--port", str(url_port),
                 "--no-access-log"], ["desk.worker"]]
    children = []
    try:
        for command in commands:
            children.append(subprocess.Popen([sys.executable, "-m", *command], cwd=ROOT))
        yield children
    finally:
        for child in children:
            child.terminate()
        for child in children:
            child.wait(timeout=15)


def test_worker_recovers_after_writer_lock(database):
    log = database.with_suffix(".log")
    with sqlite3.connect(database) as writer, log.open("wb") as output:
        writer.execute("BEGIN IMMEDIATE")
        worker = subprocess.Popen([sys.executable, "-m", "desk.worker"], cwd=ROOT,
                                  stdout=output, stderr=subprocess.STDOUT)
        try:
            deadline = time.monotonic() + 30
            while b"worker_database_busy" not in log.read_bytes():
                assert worker.poll() is None, log.read_text()
                assert time.monotonic() < deadline, "Worker never reported the lock"
                time.sleep(.1)
            writer.rollback()
            while not writer.execute("SELECT 1 FROM worker_status WHERE status='idle'").fetchone():
                assert worker.poll() is None, log.read_text()
                assert time.monotonic() < deadline, "Worker did not resume polling"
                time.sleep(.1)
        finally:
            worker.terminate()
            worker.wait(timeout=15)


def test_restart_and_scope(database):
    manage("seed")
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    url = f"http://127.0.0.1:{port}"
    client = build_opener(HTTPCookieProcessor(CookieJar()))

    def request(path, method="GET"):
        with client.open(Request(url+path, method=method), timeout=3) as reply:
            return json.load(reply)

    previous_instance = None
    for boot in range(2):
        with processes(port) as children:
            deadline = time.monotonic() + 40
            while time.monotonic() < deadline:
                assert all(p.poll() is None for p in children)
                with sqlite3.connect(database) as db:
                    worker = db.execute("SELECT instance FROM worker_status WHERE status='idle'").fetchone()
                if worker and worker[0] != previous_instance:
                    try:
                        with client.open(url+"/openapi.json", timeout=2):
                            break
                    except (URLError, TimeoutError):
                        pass
                time.sleep(.15)
            else:
                pytest.fail("API and fresh worker did not become ready")
            previous_instance = worker[0]
            if boot == 0:
                with pytest.raises(HTTPError) as denied:
                    request("/cases/D01")
                assert denied.value.code == 401
                assert request("/session","POST") == {"case_id":"D01"}
            case = request("/cases/D01")
            source = request("/cases/D01/sources/invoice-D01-bill@1")
            assert case["facts_revision"] == case["issues"][0]["invoice_revision"] == 1
            assert case["state"] == "Open" and case["runs"][0]["status"] == "completed"
            assert case["issues"][0]["posting_state"] == "unposted"
            assert source["body"]["account"] == "AC-D01" and source["current"]
            assert len(case["history"]) == 1 and len(case["sources"]) == 3
            if boot == 0:
                original = (case, source)
            else:
                assert (case, source) == original
            for path in ("/cases/D03","/cases/D01/sources/invoice-D03-bill@1?account=AC-D03",
                         "/cases/D03/sources/invoice-D03-bill@1","/cases/D01/sources/missing@1"):
                with pytest.raises(HTTPError) as denied:
                    request(path)
                assert denied.value.code == 404
            if boot == 1 and os.getenv("DESK_E2E") == "1":
                subprocess.run([shutil.which("npm.cmd") or "npm","test"], cwd=ROOT/"frontend",
                               env={**os.environ, "DESK_URL":url}, check=True)


def test_storage_boundaries(database):
    engine = engine_for_demo()
    with engine.begin() as db:
        sql = db.exec_driver_sql
        assert sql("PRAGMA foreign_keys").scalar() == 1
        assert sql("PRAGMA journal_mode").scalar() == "wal"
        assert sql("PRAGMA busy_timeout").scalar() == 3000
        assert not sql("PRAGMA foreign_key_check").all()
        assert sql("SELECT count(*) FROM source_version WHERE a='AC-D03'").scalar() == 3
        for statement in (
            "UPDATE source_version SET body='{}'",
            "DELETE FROM history",
            """INSERT INTO evidence_link VALUES
               ('Fern Distribution','AC-D01','D01','invoice-D03-bill',1)""",
            """INSERT INTO complaint_issue VALUES
               ('Fern Distribution','AC-D01','D01','D03-delivery')""",
        ):
            with pytest.raises(IntegrityError):
                sql(statement)
        # Record a workflow-only receipt on the existing facts snapshot.
        scope = {"w":"Fern Distribution","a":"AC-D01"}
        record_event(db, scope, "D01", "workflow_receipt", "test clerk", {"receipt":"R1"}, material=False)
        assert sql("SELECT facts_revision FROM complaint WHERE id='D01'").scalar() == 1
        assert sql("SELECT facts_revision FROM history WHERE complaint='D01' ORDER BY seq").scalars().all() == [1,1]
        assert record_event(db, scope, "D01", "material_change", "test clerk", {}, material=True) == 2
        assert sql("SELECT facts_revision FROM complaint WHERE id='D03'").scalar() == 1
    engine.dispose()
