"""Reassess unposted payment findings after resolving consent and negation."""
from itertools import groupby
from operator import itemgetter

from alembic import op

from desk.delivery_workflow import refresh_findings
from desk.evidence import Inventory

revision = "038_payment_consent"
down_revision = "037_embedded_withdrawals"


def upgrade():
    db = op.get_bind()
    issues = db.exec_driver_sql("""SELECT w,a,id FROM issue WHERE category='payment'
        AND provisional=0 AND effect_state!='posted' ORDER BY w,a,id""").all()
    for scope, scoped_issues in groupby(issues, key=itemgetter(0, 1)):
        inventory, advanced = Inventory(db, scope), set()
        for issue in scoped_issues:
            refresh_findings(db, scope, inventory, advanced, payment_pass=True, only=issue.id)


def downgrade():
    # Preserve approval history and posted financial records.
    pass
