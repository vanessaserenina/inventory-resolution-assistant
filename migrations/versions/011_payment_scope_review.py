"""Refresh existing payment findings against their stored customer correspondence."""
from alembic import op

revision = "011_payment_scope_review"
down_revision = "010_proof_scope"


def upgrade():
    from desk.delivery_workflow import refresh_findings
    from desk.evidence import Inventory

    db = op.get_bind()
    scopes = db.exec_driver_sql("SELECT DISTINCT w,a FROM issue WHERE category='payment' AND provisional=0").all()
    for w,a in scopes:
        inventory = Inventory(db, (w,a))
        issues = db.exec_driver_sql("""SELECT id FROM issue WHERE w=? AND a=?
            AND category='payment' AND provisional=0""", (w,a)).scalars().all()
        for issue in issues:
            refresh_findings(db, (w,a), inventory, set(), payment_pass=True, only=issue)


def downgrade():
    # Findings are append-only. Keep prior decisions, receipts and postings.
    pass
