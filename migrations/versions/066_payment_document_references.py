"""Reassess unposted payment proposals created before inline document references were protected."""
from alembic import op

from desk.delivery_workflow import refresh_unposted_payments

revision = "066_payment_document_references"
down_revision = "065_payment_source_notes"


def upgrade():
    refresh_unposted_payments(op.get_bind())


def downgrade():
    # Preserve existing decisions and financial history.
    pass
