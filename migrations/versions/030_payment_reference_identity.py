"""Recheck unposted payments after resolving entire reference lists and ambiguous labels."""
from itertools import groupby
from operator import itemgetter

from alembic import op

from desk.delivery_workflow import refresh_findings
from desk.evidence import Inventory

revision = "030_payment_reference_identity"
down_revision = "029_coordinated_payment_holds"


def upgrade():
    db = op.get_bind()
    issues = db.exec_driver_sql("""SELECT w,a,id FROM issue WHERE category='payment'
        AND provisional=0 AND effect_state!='posted' ORDER BY w,a,id""").all()
    for scope, scoped_issues in groupby(issues, key=itemgetter(0, 1)):
        inventory, advanced = Inventory(db, scope), set()
        for issue in scoped_issues:
            refresh_findings(db, scope, inventory, advanced, payment_pass=True, only=issue.id)


def downgrade():
    # Preserve published findings, receipts and financial history.
    pass
