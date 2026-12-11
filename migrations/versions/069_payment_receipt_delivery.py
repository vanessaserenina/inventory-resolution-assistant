"""Refresh unposted payment findings after separating receipt delivery instructions."""
from alembic import op

from desk.delivery_workflow import refresh_unposted_payments

revision = "069_payment_receipt_delivery"
down_revision = "068_payment_evidence_lists"


def upgrade():
    refresh_unposted_payments(op.get_bind())


def downgrade():
    # Preserve decisions and financial history.
    pass
