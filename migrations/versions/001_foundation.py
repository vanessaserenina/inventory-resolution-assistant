"""Scoped persistence for the fictional distributor."""
from alembic import op

revision = "001_foundation"
down_revision = None


def upgrade():
    op.execute("CREATE TABLE workspace (w TEXT PRIMARY KEY NOT NULL, operator TEXT NOT NULL)")
    op.execute("""CREATE TABLE customer (w TEXT NOT NULL REFERENCES workspace, a TEXT NOT NULL,
               PRIMARY KEY(w,a)) WITHOUT ROWID""")

    def scoped(name, keys, fields, refs=()):
        columns = ["w TEXT NOT NULL", "a TEXT NOT NULL", fields, f"PRIMARY KEY(w,a,{keys})",
                   "FOREIGN KEY(w,a) REFERENCES customer(w,a)"]
        for local, parent, remote in refs:
            columns.append(f"FOREIGN KEY(w,a,{local}) REFERENCES {parent}(w,a,{remote})")
        op.execute(f"CREATE TABLE {name} ({','.join(columns)}) WITHOUT ROWID")

    scoped("invoice", "id", """id TEXT, currency TEXT NOT NULL CHECK(currency='MYR'),
           revision INTEGER NOT NULL DEFAULT 1 CHECK(revision>0),
           posting_state TEXT NOT NULL DEFAULT 'unposted' CHECK(posting_state IN ('unposted','posted'))""")
    scoped("invoice_line", "invoice,id", """invoice TEXT,id TEXT,sku TEXT NOT NULL,
           boxes INTEGER NOT NULL CHECK(typeof(boxes)='integer' AND boxes>=0),
           unit_sen INTEGER NOT NULL CHECK(typeof(unit_sen)='integer' AND unit_sen>=0)""",
           [("invoice","invoice","id")])
    scoped("shipment", "id", "id TEXT,invoice TEXT NOT NULL,line TEXT NOT NULL",
           [("invoice,line","invoice_line","invoice,id")])
    scoped("source_version", "id,version", """id TEXT,version INTEGER CHECK(version>0),
           kind TEXT NOT NULL,role TEXT NOT NULL,locator TEXT NOT NULL,body TEXT NOT NULL""")
    scoped("current_source", "id", "id TEXT,version INTEGER NOT NULL",
           [("id,version","source_version","id,version")])
    scoped("complaint", "id", """id TEXT,owner TEXT NOT NULL,
           state TEXT NOT NULL DEFAULT 'Open' CHECK(state IN ('Open','Ready to close','Closed')),
           facts_revision INTEGER NOT NULL DEFAULT 1 CHECK(facts_revision>0)""")
    scoped("issue", "id", """id TEXT,invoice TEXT NOT NULL,line TEXT NOT NULL,category TEXT NOT NULL,
           coverage TEXT NOT NULL,owner TEXT NOT NULL,revision INTEGER NOT NULL DEFAULT 1 CHECK(revision>0),
           state TEXT NOT NULL DEFAULT 'Open' CHECK(state IN
           ('Open','Needs review','Awaiting evidence','Awaiting completion','Resolved')),
           UNIQUE(w,a,invoice,line,category,coverage)""", [("invoice,line","invoice_line","invoice,id")])
    scoped("complaint_issue","complaint,issue","complaint TEXT,issue TEXT",
           [("complaint","complaint","id"),("issue","issue","id")])
    scoped("message","complaint,id","complaint TEXT,id TEXT,sender TEXT NOT NULL,body TEXT NOT NULL",
           [("complaint","complaint","id")])
    scoped("attachment","complaint,message,id","complaint TEXT,message TEXT,id TEXT,source TEXT NOT NULL,version INTEGER NOT NULL",
           [("complaint,message","message","complaint,id"),("source,version","source_version","id,version")])
    scoped("evidence_link","complaint,source,version","complaint TEXT,source TEXT,version INTEGER",
           [("complaint","complaint","id"),("source,version","source_version","id,version")])
    scoped("history","complaint,seq","""complaint TEXT,seq INTEGER,kind TEXT NOT NULL,actor TEXT NOT NULL,
           facts_revision INTEGER NOT NULL,details TEXT NOT NULL""",[("complaint","complaint","id")])
    scoped("run","complaint,id","""complaint TEXT,id TEXT,operation TEXT NOT NULL,
           facts_revision INTEGER NOT NULL,status TEXT NOT NULL CHECK(status IN
           ('queued','running','completed','failed','interrupted'))""",[("complaint","complaint","id")])
    for table in ("source_version","history"):
        for action in ("UPDATE","DELETE"):
            op.execute(f"""CREATE TRIGGER immutable_{table}_{action} BEFORE {action} ON {table}
                       BEGIN SELECT RAISE(ABORT,'immutable record'); END""")
    scoped("session","token_hash","token_hash TEXT,expires INTEGER NOT NULL")
    op.execute("""CREATE TABLE worker_status (slot INTEGER PRIMARY KEY CHECK(slot=1),
               instance TEXT NOT NULL,status TEXT NOT NULL CHECK(status IN ('idle','stopped')),
               heartbeat INTEGER NOT NULL)""")


def downgrade():
    for name in ("worker_status","session","run","history","evidence_link","attachment","message",
                 "complaint_issue","issue","complaint","current_source","source_version",
                 "shipment","invoice_line","invoice","customer","workspace"):
        op.execute(f"DROP TABLE {name}")
