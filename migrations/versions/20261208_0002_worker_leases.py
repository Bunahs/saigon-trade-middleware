
"""Add worker lease fields to webhook events."""

from alembic import op
import sqlalchemy as sa


revision = "20261208_0002"
down_revision = "20261207_0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "webhook_events",
        sa.Column("locked_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "webhook_events",
        sa.Column("locked_by", sa.String(length=100), nullable=True),
    )
    op.create_index(
        "ix_webhook_status_locked_at",
        "webhook_events",
        ["status", "locked_at"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        "ix_webhook_status_locked_at",
        table_name="webhook_events",
    )
    op.drop_column("webhook_events", "locked_by")
    op.drop_column("webhook_events", "locked_at")
