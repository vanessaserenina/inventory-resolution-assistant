"""Reassess unposted payments after a coordinated change of approval status."""
from alembic import op

from desk.delivery_workflow import refresh_unposted_payments

revision = "050_coordinated_status"
down_revision = "049_shared_approval"


def upgrade():
    refresh_unposted_payments(op.get_bind())


def downgrade():
    # A downgrade preserves recorded financial effects.
    pass
