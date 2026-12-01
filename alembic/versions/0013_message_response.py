from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision = "0013_message_response"
down_revision = "0012_scheduled_daily_reports"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "scheduled_message_rules",
        sa.Column("read_response", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.add_column(
        "scheduled_messages",
        sa.Column("read_response", sa.Boolean(), nullable=False, server_default=sa.false()),
    )


def downgrade() -> None:
    op.drop_column("scheduled_messages", "read_response")
    op.drop_column("scheduled_message_rules", "read_response")
