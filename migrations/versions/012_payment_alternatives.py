"""Reassess previously linked transfers after a customer changed or questioned the reference."""
from alembic import op

from desk.delivery_workflow import refresh_findings
from desk.evidence import Inventory

revision = "012_payment_alternatives"
down_revision = "011_payment_scope_review"


def upgrade():
    db = op.get_bind()
    accounts = db.exec_driver_sql("""SELECT DISTINCT w,a FROM issue
        WHERE category='payment' AND provisional=0 AND effect_state!='posted'""").all()
    for scope in accounts:
        inventory = Inventory(db, tuple(scope))
        ids = db.exec_driver_sql("""SELECT id FROM issue WHERE w=? AND a=? AND category='payment'
            AND provisional=0 AND effect_state!='posted'""", tuple(scope)).scalars().all()
        for issue in ids:
            refresh_findings(db, tuple(scope), inventory, set(), payment_pass=True, only=issue)


def downgrade():
    # A downgrade must preserve the clerk's decision history and ledger.
    pass
