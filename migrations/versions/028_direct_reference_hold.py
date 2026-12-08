"""Refresh outstanding payment findings after recognizing withdrawals addressed directly to a transfer reference."""
from alembic import op

from desk.delivery_workflow import refresh_findings
from desk.evidence import Inventory

revision = "028_direct_reference_hold"
down_revision = "027_explicit_hold"


def upgrade():
    db = op.get_bind()
    scopes = db.exec_driver_sql("""SELECT DISTINCT w,a FROM issue WHERE category='payment'
        AND provisional=0 AND effect_state!='posted'""").all()
    for w, a in scopes:
        scope = (w, a)
        inventory, advanced = Inventory(db, scope), set()
        issues = db.exec_driver_sql("""SELECT id FROM issue WHERE (w,a)=(?,?) AND category='payment'
            AND provisional=0 AND effect_state!='posted' ORDER BY id""", scope).scalars().all()
        for issue in issues:
            refresh_findings(db, scope, inventory, advanced, payment_pass=True, only=issue)


def downgrade():
    # Published findings and financial history are retained.
    pass
