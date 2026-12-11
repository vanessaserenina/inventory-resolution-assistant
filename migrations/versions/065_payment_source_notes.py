"""Reassess unposted payments with a source note inside an approval condition."""
from alembic import op

from desk.delivery_workflow import refresh_unposted_payments

revision = "065_payment_source_notes"
down_revision = "064_payment_clause_punctuation"


def upgrade():
    refresh_unposted_payments(op.get_bind())


def downgrade():
    # Preserve existing decisions and financial history.
    pass
