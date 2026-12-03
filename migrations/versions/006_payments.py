"""Approved payments, immutable ledger entries and invoice reminder state."""
from alembic import op

revision = "006_payments"
down_revision = "005_pricing"


def upgrade():
    op.execute("""CREATE TABLE payment_allocation (
        w TEXT, a TEXT, origin_action TEXT, version INTEGER NOT NULL, invoice TEXT NOT NULL,
        transfer_id TEXT NOT NULL, amount_sen INTEGER NOT NULL CHECK(typeof(amount_sen)='integer' AND amount_sen>0),
        posted_utc TEXT NOT NULL, PRIMARY KEY(w,a,origin_action),
        FOREIGN KEY(w,a,origin_action,version) REFERENCES proposal,
        FOREIGN KEY(w,a,invoice) REFERENCES invoice) WITHOUT ROWID""")
    # An entry posts precisely its originating allocation, including its amount and UTC time.
    op.execute("""CREATE TABLE payment_ledger (
        w TEXT, a TEXT, origin_action TEXT, entry_type TEXT NOT NULL CHECK(entry_type='allocation'),
        PRIMARY KEY(w,a,origin_action), FOREIGN KEY(w,a,origin_action) REFERENCES payment_allocation
        ) WITHOUT ROWID""")
    op.execute("""CREATE TABLE payment_balance (
        w TEXT, a TEXT, invoice TEXT, balance_sen INTEGER, reminders TEXT NOT NULL,
        CHECK(reminders='active' OR (reminders='stopped' AND balance_sen IS 0)),
        PRIMARY KEY(w,a,invoice), FOREIGN KEY(w,a,invoice) REFERENCES invoice) WITHOUT ROWID""")
    for table in ("payment_allocation", "payment_ledger"):
        for operation in ("UPDATE", "DELETE"):
            op.execute(f"""CREATE TRIGGER immutable_{table}_{operation} BEFORE {operation} ON {table}
                BEGIN SELECT RAISE(ABORT,'immutable payment posting'); END""")
    from desk.delivery_workflow import refresh_account
    db = op.get_bind()
    for scope in db.exec_driver_sql("SELECT DISTINCT w,a FROM issue WHERE category='payment'").all():
        refresh_account(db, tuple(scope))


def downgrade():
    for table in ("payment_balance", "payment_ledger", "payment_allocation"):
        op.execute(f"DROP TABLE {table}")
