"""Invoice-wide and provisional scopes, per-message claims and durable routing attempts."""
from alembic import op

revision = "003_routing"
down_revision = "002_intake"


def upgrade():
    op.execute("ALTER TABLE complaint_issue RENAME TO old_link")
    op.execute("ALTER TABLE issue RENAME TO old_issue")
    op.execute("""CREATE TABLE issue (
        w TEXT, a TEXT, id TEXT, invoice TEXT, line TEXT,
        category TEXT NOT NULL CHECK(category IN ('delivery','price','payment')),
        coverage TEXT, owner TEXT NOT NULL, revision INTEGER NOT NULL DEFAULT 1 CHECK(revision>0),
        state TEXT NOT NULL DEFAULT 'Open' CHECK(state IN
          ('Open','Needs review','Awaiting evidence','Awaiting completion','Resolved')),
        provisional INTEGER NOT NULL DEFAULT 0 CHECK(provisional IN (0,1)),
        effect_state TEXT NOT NULL DEFAULT 'none' CHECK(effect_state IN ('none','staged','posted')),
        PRIMARY KEY(w,a,id), FOREIGN KEY(w,a) REFERENCES customer,
        FOREIGN KEY(w,a,invoice) REFERENCES invoice,
        FOREIGN KEY(w,a,invoice,line) REFERENCES invoice_line,
        CHECK(line IS NULL OR invoice IS NOT NULL),
        CHECK(category!='payment' OR line IS NULL),
        CHECK(provisional OR (invoice IS NOT NULL AND coverage IS NOT NULL AND
              (category='payment' OR line IS NOT NULL)))
    ) WITHOUT ROWID""")
    op.execute("""INSERT INTO issue(w,a,id,invoice,line,category,coverage,owner,revision,state)
        SELECT w,a,id,invoice,line,category,coverage,owner,revision,state FROM old_issue""")
    op.execute("""CREATE UNIQUE INDEX line_issue ON issue(w,a,category,invoice,line,coverage)
        WHERE provisional=0 AND category!='payment'""")
    # Invoice currency is constrained to MYR by the foundation schema.
    op.execute("""CREATE UNIQUE INDEX payment_issue ON issue(w,a,invoice,coverage)
        WHERE provisional=0 AND category='payment'""")
    op.execute("""CREATE TABLE complaint_issue (
        w TEXT,a TEXT,complaint TEXT,issue TEXT, PRIMARY KEY(w,a,complaint,issue),
        FOREIGN KEY(w,a,complaint) REFERENCES complaint, FOREIGN KEY(w,a,issue) REFERENCES issue
    ) WITHOUT ROWID""")
    op.execute("INSERT INTO complaint_issue SELECT * FROM old_link")
    op.execute("DROP TABLE old_link")
    op.execute("DROP TABLE old_issue")
    op.execute("""CREATE TABLE claim (
        w TEXT,a TEXT,complaint TEXT,message TEXT,position INTEGER,span TEXT NOT NULL,
        issue TEXT NOT NULL, reference TEXT, PRIMARY KEY(w,a,complaint,message,position),
        FOREIGN KEY(w,a,complaint,message) REFERENCES message,
        FOREIGN KEY(w,a,complaint,issue) REFERENCES complaint_issue
    ) WITHOUT ROWID""")
    op.execute("""INSERT INTO claim SELECT c.w,c.a,c.complaint,m.id,0,m.body,c.issue,NULL
        FROM complaint_issue c JOIN message m ON (m.w,m.a,m.complaint)=(c.w,c.a,c.complaint)
        WHERE m.id=c.complaint||'-M1'""")
    op.execute("""CREATE TABLE split_receipt (
        w TEXT,a TEXT,request_key TEXT,complaint TEXT NOT NULL,digest TEXT NOT NULL,receipt TEXT NOT NULL,
        PRIMARY KEY(w,a,request_key),FOREIGN KEY(w,a,complaint) REFERENCES complaint
    ) WITHOUT ROWID""")
    for field in ("message TEXT", "queued_at REAL", "started REAL", "deadline REAL", "lease TEXT",
                  "shortlist TEXT", "variant TEXT", "result TEXT", "trace TEXT", "error TEXT"):
        op.execute("ALTER TABLE run ADD COLUMN "+field)
    op.execute("""CREATE UNIQUE INDEX running_intake ON run(w,a,complaint)
        WHERE operation='interpret' AND status='running'""")
    op.execute("CREATE INDEX routing_queue ON run(status,queued_at)")
    op.execute("ALTER TABLE intake_receipt ADD COLUMN message_date TEXT")


def downgrade():
    op.execute("DROP INDEX routing_queue")
    op.execute("DROP INDEX running_intake")
    op.execute("DELETE FROM run WHERE operation IN ('interpret','check_sources')")
    for field in ("message","queued_at","started","deadline","lease","shortlist","variant","result","trace","error"):
        op.execute("ALTER TABLE run DROP COLUMN "+field)
    op.execute("ALTER TABLE intake_receipt DROP COLUMN message_date")
    op.execute("DROP TABLE split_receipt")
    op.execute("DROP TABLE claim")
    op.execute("ALTER TABLE complaint_issue RENAME TO phase3_link")
    op.execute("ALTER TABLE issue RENAME TO phase3_issue")
    op.execute("""CREATE TABLE issue (
        w TEXT,a TEXT,id TEXT,invoice TEXT NOT NULL,line TEXT NOT NULL,category TEXT NOT NULL,
        coverage TEXT NOT NULL,owner TEXT NOT NULL,revision INTEGER NOT NULL DEFAULT 1 CHECK(revision>0),
        state TEXT NOT NULL DEFAULT 'Open' CHECK(state IN
          ('Open','Needs review','Awaiting evidence','Awaiting completion','Resolved')),
        PRIMARY KEY(w,a,id), UNIQUE(w,a,invoice,line,category,coverage),
        FOREIGN KEY(w,a) REFERENCES customer, FOREIGN KEY(w,a,invoice,line) REFERENCES invoice_line
    ) WITHOUT ROWID""")
    op.execute("""INSERT INTO issue SELECT w,a,id,invoice,line,category,coverage,owner,revision,state
        FROM phase3_issue WHERE provisional=0 AND line IS NOT NULL""")
    op.execute("""CREATE TABLE complaint_issue (
        w TEXT,a TEXT,complaint TEXT,issue TEXT,PRIMARY KEY(w,a,complaint,issue),
        FOREIGN KEY(w,a,complaint) REFERENCES complaint,FOREIGN KEY(w,a,issue) REFERENCES issue
    ) WITHOUT ROWID""")
    op.execute("""INSERT INTO complaint_issue SELECT l.* FROM phase3_link l
        JOIN issue i ON (i.w,i.a,i.id)=(l.w,l.a,l.issue)""")
    op.execute("DROP TABLE phase3_link")
    op.execute("DROP TABLE phase3_issue")
