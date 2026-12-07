"""Reassess outstanding payments using reference history and same-thread withdrawals."""
from alembic import op

from desk.delivery_workflow import refresh_findings
from desk.evidence import Inventory

revision = "017_payment_consent_history"
down_revision = "016_finding_sources_and_consent"


def upgrade():
    db = op.get_bind()
    issues = db.exec_driver_sql("""SELECT w,a,id FROM issue WHERE category='payment'
        AND provisional=0 AND effect_state!='posted' ORDER BY w,a,id""").all()
    current = None
    for w, a, issue in issues:
        scope = (w, a)
        if scope != current:
            current, inventory, advanced = scope, Inventory(db, scope), set()
        refresh_findings(db, scope, inventory, advanced, payment_pass=True, only=issue)


def downgrade():
    # The upgrade only publishes findings. Financial and communication history is immutable.
    pass
