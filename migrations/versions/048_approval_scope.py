"""Reassess unposted findings for scoped changes to payment authority."""
from alembic import op

from desk.delivery_workflow import refresh_unposted_payments

revision = "048_approval_scope"
down_revision = "047_approval_target"


def upgrade():
    refresh_unposted_payments(op.get_bind())


def downgrade():
    # Reverting the schema version must preserve the financial history.
    pass
