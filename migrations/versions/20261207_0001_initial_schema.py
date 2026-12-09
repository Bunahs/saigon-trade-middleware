from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision = "20261207_0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "api_requests",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            nullable=False,
        ),
        sa.Column("source", sa.String(50), nullable=False),
        sa.Column("idempotency_key", sa.String(255), nullable=False),
        sa.Column("payload_hash", sa.String(64), nullable=False),
        sa.Column(
            "status",
            sa.String(20),
            server_default=sa.text("'received'"),
            nullable=False,
        ),
        sa.Column("response_data", postgresql.JSONB(), nullable=True),
        sa.Column("error_code", sa.String(100), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint(
            "source",
            "idempotency_key",
            name="uq_api_requests_source_idempotency",
        ),
    )

    op.create_index(
        "ix_api_requests_created_at",
        "api_requests",
        ["created_at"],
    )
    op.create_index(
        "ix_api_requests_status",
        "api_requests",
        ["status"],
    )

    op.create_table(
        "webhook_events",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            nullable=False,
        ),
        sa.Column("provider", sa.String(50), nullable=False),
        sa.Column("dedupe_key", sa.String(255), nullable=False),
        sa.Column("event_type", sa.String(120), nullable=True),
        sa.Column("payload", postgresql.JSONB(), nullable=False),
        sa.Column(
            "status",
            sa.String(20),
            server_default=sa.text("'received'"),
            nullable=False,
        ),
        sa.Column(
            "attempt_count",
            sa.Integer(),
            server_default=sa.text("0"),
            nullable=False,
        ),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column(
            "received_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.Column("next_attempt_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("processed_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint(
            "provider",
            "dedupe_key",
            name="uq_webhook_provider_dedupe",
        ),
    )

    op.create_index(
        "ix_webhook_status_received",
        "webhook_events",
        ["status", "received_at"],
    )
    op.create_index(
        "ix_webhook_next_attempt",
        "webhook_events",
        ["next_attempt_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_webhook_next_attempt", table_name="webhook_events")
    op.drop_index("ix_webhook_status_received", table_name="webhook_events")
    op.drop_table("webhook_events")

    op.drop_index("ix_api_requests_status", table_name="api_requests")
    op.drop_index("ix_api_requests_created_at", table_name="api_requests")
    op.drop_table("api_requests")
