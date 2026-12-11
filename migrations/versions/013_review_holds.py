"""Reassess existing findings without replaying clerk decisions or posting remedies."""
from alembic import op

from desk.delivery_workflow import refresh_findings
from desk.evidence import Inventory

revision = "013_review_holds"
down_revision = "012_payment_alternatives"


def upgrade():
    db = op.get_bind()
    for w, a in db.exec_driver_sql("SELECT DISTINCT w,a FROM issue WHERE provisional=0").all():
        scope = (w, a)
        inventory = Inventory(db, scope)
        advanced = set()
        issues = db.exec_driver_sql("""SELECT id,category FROM issue WHERE w=? AND a=? AND provisional=0
            AND (category!='payment' OR effect_state!='posted')""", scope).all()
        for issue, category in issues:
            refresh_findings(db, scope, inventory, advanced, payment_pass=(category == "payment"), only=issue)


def downgrade():
    # Previously recorded decisions, postings and review history remain intact.
    pass
