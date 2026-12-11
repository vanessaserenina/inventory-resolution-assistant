"""Refresh pending payment decisions containing ambiguous reference fragments."""
from alembic import op

from desk.delivery_workflow import refresh_unposted_payments

revision = "067_payment_reference_fragments"
down_revision = "066_payment_document_references"


def upgrade():
    refresh_unposted_payments(op.get_bind())


def downgrade():
    # Preserve existing decisions and financial history.
    pass
