"""Reassess unposted payments after binding withdrawals within each clause."""
from alembic import op

from desk.delivery_workflow import refresh_unposted_payments

revision = "052_withdrawal_scope"
down_revision = "051_labeled_status"


def upgrade():
    refresh_unposted_payments(op.get_bind())


def downgrade():
    # Preserve existing financial effects.
    pass
