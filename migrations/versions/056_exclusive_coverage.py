"""Reassess unposted transfers after narrowing approval and denial sets."""
from alembic import op

from desk.delivery_workflow import refresh_unposted_payments

revision = "056_exclusive_coverage"
down_revision = "055_transfer_exceptions"


def upgrade():
    refresh_unposted_payments(op.get_bind())


def downgrade():
    # Preserve recorded decisions and financial effects.
    pass
