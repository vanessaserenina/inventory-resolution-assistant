"""Reassess unposted transfers from workspaces already on revision 059."""
from alembic import op

from desk.delivery_workflow import refresh_unposted_payments

revision = "060_conditional_subject"
down_revision = "059_operative_approval"


def upgrade():
    refresh_unposted_payments(op.get_bind())


def downgrade():
    # Preserve existing decisions and financial history.
    pass
