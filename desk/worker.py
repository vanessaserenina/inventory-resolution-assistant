"""Drain durable language events in a single worker process."""
import asyncio
import logging
import signal
import sqlite3
import time
import uuid
from threading import Event

from sqlalchemy.exc import OperationalError

from .db import engine_for_demo
from .runs import process
from .rechecks import drain_one


def main():
    stopped = Event()
    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, lambda *_: stopped.set())
    run(stopped)


def run(stopped):
    engine = engine_for_demo()
    instance = uuid.uuid4().hex
    logging.basicConfig(level=logging.INFO)
    logging.info("worker_started instance=%s", instance)
    while not stopped.is_set():
        try:
            with engine.begin() as db:
                db.exec_driver_sql("""INSERT INTO worker_status VALUES (1,?,'idle',?)
                    ON CONFLICT(slot) DO UPDATE SET instance=excluded.instance,
                    status=excluded.status,heartbeat=excluded.heartbeat""", (instance, int(time.time())))
            checked = drain_one(engine)
            if asyncio.run(process(engine, instance)) or checked:
                continue
        except OperationalError as exc:
            # Extended SQLite result codes retain the primary code in the low byte.
            primary = getattr(exc.orig, "sqlite_errorcode", 0) & 0xff
            if primary not in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED):
                raise
            logging.warning("worker_database_busy instance=%s", instance)
        stopped.wait(.4)
    with engine.begin() as db:
        db.exec_driver_sql("UPDATE worker_status SET status='stopped' WHERE instance=?", (instance,))
    engine.dispose()


if __name__ == "__main__":
    main()
