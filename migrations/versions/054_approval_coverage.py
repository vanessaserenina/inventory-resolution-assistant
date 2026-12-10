"""Reassess unposted payments for qualified sentences and direct exclusions."""
from alembic import op

from desk.delivery_workflow import refresh_unposted_payments

revision = "054_approval_coverage"
down_revision = "053_approval_exclusions"


def upgrade():
    refresh_unposted_payments(op.get_bind())


def downgrade():
    # Preserve recorded financial effects.
    pass
