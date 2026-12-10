"""Reassess unposted transfers with a condition after introductory wording."""
from alembic import op

from desk.delivery_workflow import refresh_unposted_payments

revision = "062_prefaced_payment_conditions"
down_revision = "061_joined_payment_conditions"


def upgrade():
    refresh_unposted_payments(op.get_bind())


def downgrade():
    # Preserve existing decisions and financial history.
    pass
