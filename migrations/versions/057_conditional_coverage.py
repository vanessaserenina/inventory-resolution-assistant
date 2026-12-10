"""Recheck unposted transfers for conditional approvals and negative lists."""
from alembic import op

from desk.delivery_workflow import refresh_unposted_payments

revision = "057_conditional_coverage"
down_revision = "056_exclusive_coverage"


def upgrade():
    refresh_unposted_payments(op.get_bind())


def downgrade():
    # Keep the recorded decisions and financial history.
    pass
