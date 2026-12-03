"""Backfill the first price finding for previously confirmed price issues."""
from alembic import op

from desk.delivery_workflow import refresh_account

revision = "005_pricing"
down_revision = "004_delivery"


def upgrade():
    db = op.get_bind()
    for scope in db.exec_driver_sql("SELECT DISTINCT w,a FROM issue WHERE category='price'").all():
        refresh_account(db,tuple(scope))


def downgrade():
    # Findings and posted receipts are immutable business history in the shared tables.
    pass
