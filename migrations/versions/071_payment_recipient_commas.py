"""Reassess unposted payment findings containing surname-first recipients."""
from alembic import op

from desk.delivery_workflow import refresh_unposted_payments

revision = "071_payment_recipient_commas"
down_revision = "070_payment_receipt_addressees"


def upgrade():
    refresh_unposted_payments(op.get_bind())


def downgrade():
    # Preserve decisions and financial history.
    pass
