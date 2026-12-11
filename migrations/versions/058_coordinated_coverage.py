"""Reassess unposted transfers after binding lists in conditions and denials."""
from alembic import op

from desk.delivery_workflow import refresh_unposted_payments

revision = "058_coordinated_coverage"
down_revision = "057_conditional_coverage"


def upgrade():
    refresh_unposted_payments(op.get_bind())


def downgrade():
    # Preserve existing decisions and financial history.
    pass
