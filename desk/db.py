import os
from pathlib import Path

from sqlalchemy import URL, create_engine, event

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DB = ROOT / ".demo" / "desk.sqlite3"


def engine_for_demo():
    path = Path(os.environ.get("DESK_DB", DEFAULT_DB)).resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    engine = create_engine(URL.create("sqlite", database=str(path)))

    @event.listens_for(engine, "connect")
    def configure(connection, _):
        connection.execute("PRAGMA busy_timeout=3000")
        connection.execute("PRAGMA foreign_keys=ON")
        connection.execute("PRAGMA recursive_triggers=ON")
        connection.execute("PRAGMA journal_mode=WAL")

    return engine
