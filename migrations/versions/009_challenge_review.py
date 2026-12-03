"""Reevaluate recorded challenges when upgrading an existing Phase 8 database."""
from alembic import op

revision = "009_challenge_review"
down_revision = "008_communication"


def upgrade():
    from desk.delivery_workflow import refresh_findings
    from desk.evidence import Inventory

    db = op.get_bind()
    challenged = db.exec_driver_sql("""SELECT DISTINCT i.w,i.a,i.id,i.category
        FROM issue i JOIN history h ON (h.w,h.a)=(i.w,i.a)
        AND json_extract(h.details,'$.issue')=i.id WHERE h.kind='outcome_challenged'""").all()
    for workspace,account,issue,category in challenged:
        scope = (workspace,account)
        refresh_findings(db,scope,Inventory(db,scope),set(),category=="payment",only=issue)


def downgrade():
    # The migration only appends findings and audit history.
    pass
