"""Reassess outstanding payment consent and completed replacement receipts."""
from alembic import op

from desk.delivery_workflow import refresh_findings
from desk.evidence import Inventory

revision = "015_recheck_transfer_receiving"
down_revision = "014_receipt_and_payment_holds"


def upgrade():
    db = op.get_bind()
    for w, a in db.exec_driver_sql("SELECT DISTINCT w,a FROM issue WHERE provisional=0").all():
        scope = (w, a)
        inventory = Inventory(db, scope)
        advanced = set()
        for issue, category in db.exec_driver_sql("""SELECT i.id,i.category FROM issue i
                WHERE (i.w,i.a)=(?,?) AND i.provisional=0 AND (
                    (i.category='payment' AND i.effect_state!='posted') OR
                    (i.category='delivery' AND EXISTS (SELECT 1 FROM remedy r
                     WHERE (r.w,r.a,r.issue)=(i.w,i.a,i.id)
                     AND r.kind='replacement' AND r.state='completed')))
                ORDER BY i.category,i.id""", scope).all():
            refresh_findings(db, scope, inventory, advanced, payment_pass=(category == "payment"), only=issue)


def downgrade():
    # Reassessment appends findings. Historical decisions and sends remain immutable.
    pass
