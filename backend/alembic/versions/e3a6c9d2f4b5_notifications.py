"""notification preferences, push devices and delivery marker on alerts

Revision ID: e3a6c9d2f4b5
Revises: d2f5b8c1e3a4
"""

import sqlalchemy as sa

from alembic import op

revision = "e3a6c9d2f4b5"
down_revision = "d2f5b8c1e3a4"
branch_labels = None
depends_on = None


def _user(**kw) -> sa.Column:
    return sa.Column(
        "user_id",
        sa.Integer(),
        sa.ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        **kw,
    )


def upgrade() -> None:
    op.add_column("alerts", sa.Column("notified_at", sa.DateTime(timezone=True)))
    # Alerts that already exist are not sent out when notifications are first switched on.
    op.execute("UPDATE alerts SET notified_at = now()")
    op.create_table(
        "notification_preferences",
        _user(primary_key=True, autoincrement=False),
        sa.Column("min_severity", sa.String(16), server_default="critical", nullable=False),
        sa.Column("email_enabled", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.CheckConstraint("min_severity IN ('warning', 'critical')", name="severity_valid"),
    )
    op.create_table(
        "push_subscriptions",
        sa.Column("id", sa.Integer(), primary_key=True),
        _user(),
        sa.Column("endpoint", sa.String(1000), nullable=False),
        sa.Column("p256dh", sa.String(200), nullable=False),
        sa.Column("auth", sa.String(100), nullable=False),
        sa.Column("device", sa.String(120), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.UniqueConstraint("endpoint", name="uq_push_subscriptions_endpoint"),
    )
    op.create_index("ix_push_subscriptions_user_id", "push_subscriptions", ["user_id"])


def downgrade() -> None:
    op.drop_table("push_subscriptions")
    op.drop_table("notification_preferences")
    op.drop_column("alerts", "notified_at")
