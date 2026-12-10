"""Reassess unposted payments after recognizing receipt addressees."""
from alembic import op

from desk.delivery_workflow import refresh_unposted_payments

revision = "070_payment_receipt_addressees"
down_revision = "069_payment_receipt_delivery"


def upgrade():
    refresh_unposted_payments(op.get_bind())


def downgrade():
    # Preserve decisions and financial history.
    pass
