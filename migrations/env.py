from alembic import context
from desk.db import engine_for_demo

engine = engine_for_demo()
with engine.begin() as connection:
    # SQLite's legacy driver otherwise autocommits DDL before the first DML.
    connection.exec_driver_sql("BEGIN IMMEDIATE")
    context.configure(connection=connection)
    with context.begin_transaction():
        context.run_migrations()
engine.dispose()
