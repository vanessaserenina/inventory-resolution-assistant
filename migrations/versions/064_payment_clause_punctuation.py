"""Reassess unposted payments whose approval condition contains punctuation."""
from alembic import op

from desk.delivery_workflow import refresh_unposted_payments

revision = "064_payment_clause_punctuation"
down_revision = "063_conditional_clause_scope"


def upgrade():
    refresh_unposted_payments(op.get_bind())


def downgrade():
    # Preserve existing decisions and financial history.
    pass
