"""Recheck unposted payments for accounts that have used conjunctions as identifiers."""
import re
from itertools import groupby
from operator import itemgetter

from alembic import op

from desk.delivery_workflow import refresh_findings
from desk.evidence import Inventory
from desk.payment_scope import PAYMENT_ALIASES

revision = "032_payment_conjunction_labels"
down_revision = "031_payment_hold_context"


def upgrade():
    db = op.get_bind()
    issues = db.exec_driver_sql("""SELECT w,a,id FROM issue WHERE category='payment'
        AND provisional=0 AND effect_state!='posted' ORDER BY w,a,id""").all()
    for scope, scoped_issues in groupby(issues, key=itemgetter(0, 1)):
        inventory = Inventory(db, scope)
        names = (row[key] for _, _, _, row in inventory.finance_versions
                 for key in PAYMENT_ALIASES if row.get(key))
        if any(re.match(r"(?:and/or|and|or)(?:\s|$)", name, re.I) for name in names):
            advanced = set()
            for issue in scoped_issues:
                refresh_findings(db, scope, inventory, advanced, payment_pass=True, only=issue.id)


def downgrade():
    # Preserve historical findings and financial records.
    pass
