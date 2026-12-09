"""Reassess unposted findings for separately qualified transfers in one approval statement."""
from alembic import op

from desk.delivery_workflow import refresh_unposted_payments

revision = "049_shared_approval"
down_revision = "048_approval_scope"


def upgrade():
    refresh_unposted_payments(op.get_bind())


def downgrade():
    # Reverting the schema version must preserve the financial history.
    pass
