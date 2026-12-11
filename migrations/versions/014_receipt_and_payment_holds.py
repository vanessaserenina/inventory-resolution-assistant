"""Reassess confirmed payment claims and locally posted credits without replaying effects."""
from alembic import op

from desk.delivery_workflow import refresh_findings
from desk.evidence import Inventory

revision = "014_receipt_and_payment_holds"
down_revision = "013_review_holds"


def upgrade():
    db = op.get_bind()
    for w, a in db.exec_driver_sql("SELECT DISTINCT w,a FROM issue WHERE provisional=0").all():
        scope = (w, a)
        inventory = Inventory(db, scope)
        advanced = set()
        issues = db.exec_driver_sql("""SELECT i.id,i.category FROM issue i WHERE i.w=? AND i.a=?
            AND i.provisional=0 AND ((i.category='payment' AND i.effect_state!='posted')
              OR EXISTS (SELECT 1 FROM remedy r WHERE (r.w,r.a)=(i.w,i.a)
                AND r.state='completed' AND r.kind='credit' AND (r.issue=i.id OR EXISTS
                  (SELECT 1 FROM bundle_member b WHERE (b.w,b.a,b.remedy,b.issue)=(r.w,r.a,r.id,i.id)))))
            ORDER BY i.category='payment',i.id""", scope).all()
        for issue, category in issues:
            refresh_findings(db, scope, inventory, advanced, payment_pass=(category == "payment"), only=issue)


def downgrade():
    # Source history, ledger entries and original closure records are immutable.
    pass
