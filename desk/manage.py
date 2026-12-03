"""Migrate, seed, or rebuild the fixed local demo after stopping both processes."""
import argparse
import os
from alembic import command
from alembic.config import Config

from .db import DEFAULT_DB, ROOT
from .seed import seed


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=("migrate", "seed", "reset"))
    action = parser.parse_args().action
    config = Config(str(ROOT / "alembic.ini"))
    if action == "reset":
        if "DESK_DB" in os.environ or DEFAULT_DB.resolve() != DEFAULT_DB:
            parser.error("reset only operates on the default .demo database")
        command.downgrade(config, "base")
    if action in ("migrate", "reset"):
        command.upgrade(config, "head")
    if action in ("seed", "reset"):
        seed()


if __name__ == "__main__":
    main()
