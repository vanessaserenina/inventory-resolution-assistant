"""Recover provable scopes for historical customer signature disputes."""
from alembic import op

from desk.audit import record_event
from desk.delivery_workflow import SIGNED_PROOF_DISPUTE, named_invoices, refresh_findings
from desk.evidence import Inventory
from desk.intake import Envelope, fingerprint

revision = "010_proof_scope"
down_revision = "009_challenge_review"


def upgrade():
    db = op.get_bind()
    sql = db.exec_driver_sql
    messages = sql("""SELECT r.*,m.body FROM intake_receipt r JOIN message m
        ON (m.w,m.a,m.complaint,m.id)=(r.w,r.a,r.complaint,r.message)
        WHERE m.sender='customer' AND NOT EXISTS (SELECT 1 FROM history h
        WHERE (h.w,h.a,h.complaint)=(r.w,r.a,r.complaint) AND h.kind='signed_proof_disputed'
        AND json_extract(h.details,'$.message')=m.id)""").mappings().all()
    recheck = set()
    for row in messages:
        if not SIGNED_PROOF_DISPUTE.search(row["body"]):
            continue
        scope = (row["w"],row["a"])
        args = (*scope,row["complaint"])
        linked = sql("""SELECT i.id,i.invoice FROM complaint_issue c JOIN issue i
            ON (c.w,c.a,c.issue)=(i.w,i.a,i.id) WHERE c.w=? AND c.a=? AND c.complaint=?
            AND i.category='delivery'""",args).mappings().all()
        event = Envelope(mailbox=row["mailbox"],message_id=row["external_id"],thread_ref=row["thread_ref"],
                         request_ref=row["request_ref"],message_date=row["message_date"],
                         sender="customer",text=row["body"])
        if fingerprint(event)==row["digest"]:
            # The fingerprint proves there was no explicit selector or attachment.
            invoices = named_invoices(linked,event.text)
            targets = [r["id"] for r in linked if r["invoice"] in invoices]
        else:
            # Before scope was persisted, the intake hash still covered explicit
            # selections. Accept a single ID only if it recreates the original hash.
            candidates = sql("""SELECT DISTINCT json_extract(details,'$.issue') FROM history
                WHERE w=? AND a=? AND complaint=? AND kind='outcome_challenged'""",args).scalars()
            targets = [i for i in candidates if i and
                       fingerprint(event.model_copy(update={"challenged_issues":[i]}))==row["digest"]]
        if targets:
            record_event(db,dict(w=scope[0],a=scope[1]),row["complaint"],"signed_proof_disputed","migration",
                         dict(message=row["message"],issues=sorted(targets)),material=False)
            recheck.update((*scope,r["id"]) for r in linked)
    for w,a,issue in sorted(recheck):
        refresh_findings(db,(w,a),Inventory(db,(w,a)),set(),False,only=issue)


def downgrade():
    # The migration only appends audit events and findings.
    pass
