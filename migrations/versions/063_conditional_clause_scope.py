"""Reassess unposted findings created before clause-based condition recognition."""
from alembic import op

from desk.delivery_workflow import refresh_unposted_payments

revision = "063_conditional_clause_scope"
down_revision = "062_prefaced_payment_conditions"


def upgrade():
    refresh_unposted_payments(op.get_bind())


def downgrade():
    # Preserve existing decisions and financial history.
    pass
