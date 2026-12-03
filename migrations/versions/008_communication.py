"""Complaint-owned, versioned correspondence and closure receipts."""
from alembic import op

revision = "008_communication"
down_revision = "007_reconciliation"


def upgrade():
    op.execute("""CREATE TABLE complaint_update (
        w TEXT, a TEXT, complaint TEXT, version INTEGER, facts_revision INTEGER NOT NULL,
        digest TEXT NOT NULL, preview TEXT NOT NULL, PRIMARY KEY(w,a,complaint,version),
        FOREIGN KEY(w,a,complaint) REFERENCES complaint) WITHOUT ROWID""")
    op.execute("""CREATE TABLE update_decision (
        w TEXT, a TEXT NOT NULL, complaint TEXT NOT NULL, version INTEGER NOT NULL,
        request_key TEXT, payload_hash TEXT NOT NULL, receipt TEXT NOT NULL,
        PRIMARY KEY(w,request_key), UNIQUE(w,a,complaint,version),
        FOREIGN KEY(w,a,complaint,version) REFERENCES complaint_update) WITHOUT ROWID""")
    op.execute("""CREATE TABLE closure_receipt (
        w TEXT, a TEXT, complaint TEXT, facts_revision INTEGER, final_version INTEGER NOT NULL,
        receipt TEXT NOT NULL, PRIMARY KEY(w,a,complaint,facts_revision),
        FOREIGN KEY(w,a,complaint,final_version) REFERENCES update_decision(w,a,complaint,version)
        ) WITHOUT ROWID""")
    for table in ("complaint_update","update_decision","closure_receipt"):
        for operation in ("UPDATE","DELETE"):
            op.execute(f"""CREATE TRIGGER immutable_{table}_{operation} BEFORE {operation} ON {table}
                BEGIN SELECT RAISE(ABORT,'immutable record'); END""")


def downgrade():
    for table in ("closure_receipt","update_decision","complaint_update"):
        op.execute(f"DROP TABLE {table}")
