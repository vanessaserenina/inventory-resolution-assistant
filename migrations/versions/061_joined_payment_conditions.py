"""Reassess unposted transfers whose approvals have joined prerequisites."""
from alembic import op

from desk.delivery_workflow import refresh_unposted_payments

revision = "061_joined_payment_conditions"
down_revision = "060_conditional_subject"


def upgrade():
    refresh_unposted_payments(op.get_bind())


def downgrade():
    # Preserve existing decisions and financial history.
    pass
