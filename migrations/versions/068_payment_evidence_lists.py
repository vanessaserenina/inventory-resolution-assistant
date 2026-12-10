"""Reassess pending payment decisions with comma-separated evidence."""
from alembic import op

from desk.delivery_workflow import refresh_unposted_payments

revision = "068_payment_evidence_lists"
down_revision = "067_payment_reference_fragments"


def upgrade():
    refresh_unposted_payments(op.get_bind())


def downgrade():
    # Preserve decisions and financial history.
    pass
