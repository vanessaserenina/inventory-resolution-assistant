"""Drain durable language events in a single worker process."""
import asyncio
import logging
import signal
import time
import uuid
from threading import Event

from .db import engine_for_demo
from .runs import process
from .rechecks import drain_one


def main():
    engine = engine_for_demo()
    stopped = Event()
    instance = uuid.uuid4().hex
    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, lambda *_: stopped.set())
    logging.basicConfig(level=logging.INFO)
    logging.info("worker_started instance=%s", instance)
    while not stopped.is_set():
        with engine.begin() as db:
            db.exec_driver_sql("""INSERT INTO worker_status VALUES (1,?,'idle',?)
                ON CONFLICT(slot) DO UPDATE SET instance=excluded.instance,
                status=excluded.status,heartbeat=excluded.heartbeat""", (instance, int(time.time())))
        checked = drain_one(engine)
        if not asyncio.run(process(engine, instance)) and not checked:
            stopped.wait(.4)
    with engine.begin() as db:
        db.exec_driver_sql("UPDATE worker_status SET status='stopped' WHERE instance=?", (instance,))
    engine.dispose()


if __name__ == "__main__":
    main()
