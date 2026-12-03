"""Delivery findings, versioned approvals, simulated sends and posted credits."""
from alembic import op

revision = "004_delivery"
down_revision = "003_routing"


def upgrade():
    op.execute("""CREATE TABLE delivery_finding (
        w TEXT, a TEXT, complaint TEXT, issue TEXT, seq INTEGER, facts_revision INTEGER NOT NULL,
        body TEXT NOT NULL, PRIMARY KEY(w,a,complaint,issue,seq),
        FOREIGN KEY(w,a,complaint) REFERENCES complaint, FOREIGN KEY(w,a,issue) REFERENCES issue
    ) WITHOUT ROWID""")
    op.execute("""CREATE TABLE proposal (
        w TEXT, a TEXT, id TEXT, version INTEGER, complaint TEXT NOT NULL, issue TEXT NOT NULL,
        facts_revision INTEGER NOT NULL, digest TEXT NOT NULL, preview TEXT NOT NULL,
        PRIMARY KEY(w,a,id,version), FOREIGN KEY(w,a,complaint) REFERENCES complaint,
        FOREIGN KEY(w,a,issue) REFERENCES issue
    ) WITHOUT ROWID""")
    op.execute("""CREATE TABLE action_receipt (
        w TEXT, a TEXT NOT NULL, request_key TEXT, proposal TEXT NOT NULL, version INTEGER NOT NULL,
        payload_hash TEXT NOT NULL, receipt TEXT NOT NULL, PRIMARY KEY(w,request_key),
        UNIQUE(w,a,proposal,version), FOREIGN KEY(w,a,proposal,version) REFERENCES proposal
    ) WITHOUT ROWID""")
    op.execute("""CREATE TABLE outbox (
        w TEXT, a TEXT, id TEXT, issue TEXT NOT NULL, recipient TEXT NOT NULL, body TEXT NOT NULL,
        PRIMARY KEY(w,a,id), FOREIGN KEY(w,a,issue) REFERENCES issue
    ) WITHOUT ROWID""")
    op.execute("""CREATE TABLE requirement (
        w TEXT, a TEXT, issue TEXT, owner TEXT, record TEXT, target TEXT, request TEXT NOT NULL,
        open INTEGER NOT NULL CHECK(open IN (0,1)), PRIMARY KEY(w,a,issue,owner,record,target),
        FOREIGN KEY(w,a,request) REFERENCES outbox
    ) WITHOUT ROWID""")
    op.execute("""CREATE TABLE remedy (
        w TEXT, a TEXT, id TEXT, issue TEXT NOT NULL, invoice TEXT NOT NULL, line TEXT NOT NULL,
        shipment TEXT NOT NULL, coverage TEXT NOT NULL, kind TEXT NOT NULL, approved TEXT NOT NULL,
        state TEXT NOT NULL CHECK(state IN ('staged','held','completed')),
        PRIMARY KEY(w,a,id), UNIQUE(w,a,invoice,line,shipment,coverage),
        FOREIGN KEY(w,a,invoice,line) REFERENCES invoice_line, FOREIGN KEY(w,a,issue) REFERENCES issue
    ) WITHOUT ROWID""")
    op.execute("""CREATE TABLE delivery_completion (
        w TEXT, a TEXT, remedy TEXT, kind TEXT NOT NULL, external_id TEXT NOT NULL,
        source TEXT NOT NULL, version INTEGER NOT NULL, receipt TEXT NOT NULL,
        PRIMARY KEY(w,a,remedy), UNIQUE(w,a,kind,external_id),
        FOREIGN KEY(w,a,remedy) REFERENCES remedy, FOREIGN KEY(w,a,source,version) REFERENCES source_version
    ) WITHOUT ROWID""")
    op.execute("""CREATE TABLE credit_entry (
        w TEXT, a TEXT, remedy TEXT, component TEXT NOT NULL, amount_sen INTEGER NOT NULL CHECK(amount_sen>0),
        PRIMARY KEY(w,a,remedy,component), FOREIGN KEY(w,a,remedy) REFERENCES delivery_completion
    ) WITHOUT ROWID""")
    for table in ("delivery_finding","proposal","action_receipt","outbox","delivery_completion","credit_entry"):
        for operation in ("UPDATE","DELETE"):
            op.execute(f"""CREATE TRIGGER immutable_{table}_{operation} BEFORE {operation} ON {table}
                BEGIN SELECT RAISE(ABORT,'immutable record'); END""")
    from desk.delivery_workflow import refresh_account
    db = op.get_bind()
    for scope in db.exec_driver_sql("SELECT w,a FROM customer").all():
        refresh_account(db, tuple(scope))


def downgrade():
    for table in ("credit_entry","delivery_completion","remedy","requirement","outbox",
                  "action_receipt","proposal","delivery_finding"):
        op.execute(f"DROP TABLE {table}")
