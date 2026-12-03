"""Link approved components and persist deterministic dependency work."""
from alembic import op

revision = "007_reconciliation"
down_revision = "006_payments"


def upgrade():
    op.execute("""CREATE TABLE bundle_member (
        w TEXT, a TEXT, issue TEXT, remedy TEXT NOT NULL, PRIMARY KEY(w,a,issue),
        FOREIGN KEY(w,a,issue) REFERENCES issue, FOREIGN KEY(w,a,remedy) REFERENCES remedy
    ) WITHOUT ROWID""")
    op.execute("""CREATE TABLE issue_dependency (
        w TEXT, a TEXT, kind TEXT, target TEXT, issue TEXT, signature TEXT NOT NULL,
        PRIMARY KEY(w,a,kind,target,issue), FOREIGN KEY(w,a,issue) REFERENCES issue
    ) WITHOUT ROWID""")
    op.execute("""CREATE TABLE issue_recheck (
        w TEXT, a TEXT, issue TEXT, target_revision INTEGER NOT NULL,
        PRIMARY KEY(w,a,issue), FOREIGN KEY(w,a,issue) REFERENCES issue
    ) WITHOUT ROWID""")
    # A verified equal price still has an explicit zero-valued price component.
    op.execute("ALTER TABLE credit_entry RENAME TO prior_credit_entry")
    op.execute("""CREATE TABLE credit_entry (
        w TEXT, a TEXT, remedy TEXT, component TEXT, amount_sen INTEGER NOT NULL
        CHECK(typeof(amount_sen)='integer' AND amount_sen>=0), PRIMARY KEY(w,a,remedy,component),
        FOREIGN KEY(w,a,remedy) REFERENCES delivery_completion
    ) WITHOUT ROWID""")
    op.execute("INSERT INTO credit_entry SELECT * FROM prior_credit_entry")
    op.execute("DROP TABLE prior_credit_entry")
    for operation in ("UPDATE","DELETE"):
        op.execute(f"""CREATE TRIGGER immutable_credit_entry_{operation} BEFORE {operation} ON credit_entry
            BEGIN SELECT RAISE(ABORT,'immutable record'); END""")
    from desk.delivery_workflow import refresh_account
    db = op.get_bind()
    for scope in db.exec_driver_sql("SELECT w,a FROM customer").all():
        refresh_account(db,tuple(scope))


def downgrade():
    for table in ("issue_recheck","issue_dependency","bundle_member"):
        op.execute(f"DROP TABLE {table}")
