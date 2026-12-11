"""Reassess unposted payments after binding explicit transfer exceptions."""
from alembic import op

from desk.delivery_workflow import refresh_unposted_payments

revision = "055_transfer_exceptions"
down_revision = "054_approval_coverage"


def upgrade():
    refresh_unposted_payments(op.get_bind())


def downgrade():
    # Keep recorded financial decisions and their receipts.
    pass
