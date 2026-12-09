"""Reassess unposted findings for the transfer explicitly named in an approval change."""
from itertools import groupby
from operator import itemgetter

from alembic import op

from desk.delivery_workflow import refresh_findings
from desk.evidence import Inventory

revision = "047_approval_target"
down_revision = "046_approval_status"


def upgrade():
    db = op.get_bind()
    issues = db.exec_driver_sql("""SELECT w,a,id FROM issue WHERE category='payment'
        AND provisional=0 AND effect_state!='posted' ORDER BY w,a,id""").all()
    for scope, scoped_issues in groupby(issues, key=itemgetter(0, 1)):
        inventory, advanced = Inventory(db, scope), set()
        for issue in scoped_issues:
            refresh_findings(db, scope, inventory, advanced, payment_pass=True, only=issue.id)


def downgrade():
    # Reverting the schema version must preserve the financial history.
    pass
