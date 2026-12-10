"""Reassess unposted transfers with approvals subject to verification."""
from alembic import op

from desk.delivery_workflow import refresh_unposted_payments

revision = "059_operative_approval"
down_revision = "058_coordinated_coverage"


def upgrade():
    refresh_unposted_payments(op.get_bind())


def downgrade():
    # Preserve existing decisions and financial history.
    pass
