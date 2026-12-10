"""Reassess unposted transfers after cross-sentence and partial withdrawals."""
from alembic import op

from desk.delivery_workflow import refresh_unposted_payments

revision = "053_approval_exclusions"
down_revision = "052_withdrawal_scope"


def upgrade():
    refresh_unposted_payments(op.get_bind())


def downgrade():
    # Preserve recorded financial effects.
    pass
