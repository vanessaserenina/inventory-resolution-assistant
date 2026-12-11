"""Refresh unposted findings affected by a labeled transfer withdrawal."""
from alembic import op

from desk.delivery_workflow import refresh_unposted_payments

revision = "051_labeled_status"
down_revision = "050_coordinated_status"


def upgrade():
    refresh_unposted_payments(op.get_bind())


def downgrade():
    # A downgrade preserves recorded financial effects.
    pass
