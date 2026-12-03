"""Scoped import provenance, inbox receipts, and clerk-confirmed evidence links."""
from alembic import op

revision = "002_intake"
down_revision = "001_foundation"


def upgrade():
    op.execute("""CREATE TABLE provenance (
        w TEXT, a TEXT, source TEXT, version INTEGER, filename TEXT NOT NULL,
        row_number INTEGER NOT NULL, raw_header TEXT NOT NULL, raw_row TEXT NOT NULL,
        importer TEXT NOT NULL, received TEXT,
        PRIMARY KEY(w,a,source,version),
        FOREIGN KEY(w,a,source,version) REFERENCES source_version(w,a,id,version)
    ) WITHOUT ROWID""")
    for action in ("UPDATE", "DELETE"):
        op.execute(f"""CREATE TRIGGER immutable_provenance_{action} BEFORE {action} ON provenance
            BEGIN SELECT RAISE(ABORT,'immutable provenance'); END""")
    op.execute("""CREATE TABLE import_receipt (
        w TEXT, a TEXT, id TEXT, adapter TEXT NOT NULL, filename TEXT NOT NULL,
        received TEXT NOT NULL, status TEXT NOT NULL, content TEXT NOT NULL,
        details TEXT NOT NULL, PRIMARY KEY(w,a,id), FOREIGN KEY(w,a) REFERENCES customer
    ) WITHOUT ROWID""")
    op.execute("""CREATE TABLE intake_receipt (
        w TEXT, a TEXT, mailbox TEXT, external_id TEXT, complaint TEXT NOT NULL,
        message TEXT NOT NULL, digest TEXT NOT NULL, receipt TEXT NOT NULL,
        thread_ref TEXT, request_ref TEXT, received TEXT,
        PRIMARY KEY(w,a,mailbox,external_id),
        FOREIGN KEY(w,a,complaint,message) REFERENCES message
    ) WITHOUT ROWID""")
    op.execute("""CREATE TABLE conversation_ref (
        w TEXT, a TEXT, kind TEXT, ref TEXT, complaint TEXT NOT NULL,
        PRIMARY KEY(w,a,kind,ref), FOREIGN KEY(w,a,complaint) REFERENCES complaint
    ) WITHOUT ROWID""")
    op.execute("""CREATE TABLE attachment_outcome (
        w TEXT, a TEXT, complaint TEXT, message TEXT, position INTEGER,
        filename TEXT NOT NULL, adapter TEXT NOT NULL, status TEXT NOT NULL,
        reason TEXT NOT NULL, receipt_id TEXT,
        PRIMARY KEY(w,a,complaint,message,position),
        FOREIGN KEY(w,a,complaint,message) REFERENCES message,
        FOREIGN KEY(w,a,receipt_id) REFERENCES import_receipt
    ) WITHOUT ROWID""")
    op.execute("""CREATE TABLE case_line (
        w TEXT, a TEXT, complaint TEXT, invoice TEXT, line TEXT,
        PRIMARY KEY(w,a,complaint,invoice,line),
        FOREIGN KEY(w,a,complaint) REFERENCES complaint,
        FOREIGN KEY(w,a,invoice,line) REFERENCES invoice_line
    ) WITHOUT ROWID""")
    op.execute("""CREATE TABLE confirmed_mapping (
        w TEXT, a TEXT, complaint TEXT, source TEXT, version INTEGER, invoice TEXT NOT NULL,
        line TEXT NOT NULL, PRIMARY KEY(w,a,complaint,source,version),
        FOREIGN KEY(w,a,complaint,source,version) REFERENCES evidence_link,
        FOREIGN KEY(w,a,complaint,invoice,line) REFERENCES case_line
    ) WITHOUT ROWID""")
    op.execute("""INSERT INTO case_line SELECT c.w,c.a,c.complaint,i.invoice,i.line
        FROM complaint_issue c JOIN issue i ON (i.w,i.a,i.id)=(c.w,c.a,c.issue)
        GROUP BY c.w,c.a,c.complaint,i.invoice,i.line""")
    op.execute("INSERT INTO conversation_ref SELECT w,a,'thread',id,id FROM complaint")
    # v1's only writer was the development checkpoint loader.
    from desk.seed import enrich_checkpoint
    db = op.get_bind()
    for case in ("D01", "D03"):
        enrich_checkpoint(db, case)


def downgrade():
    for name in ("confirmed_mapping", "case_line", "attachment_outcome", "conversation_ref",
                 "intake_receipt", "import_receipt", "provenance"):
        op.execute(f"DROP TABLE {name}")
