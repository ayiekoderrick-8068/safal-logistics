"""delivery orders, trip notes, proof of delivery and transit confirmation

Revision ID: b9d3f6a8c0e2
Revises: a8c2e5f7b9d1
"""

import sqlalchemy as sa

from alembic import op

revision = "b9d3f6a8c0e2"
down_revision = "a8c2e5f7b9d1"
branch_labels = None
depends_on = None

DISPATCH_COLUMNS = (
    ("in_transit_at", sa.DateTime(timezone=True)),
    ("received_by", sa.String(120)),
    ("delivery_note", sa.String(500)),
    ("odometer_start_km", sa.Numeric(10, 1)),
    ("odometer_end_km", sa.Numeric(10, 1)),
)


def _at(name: str) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False)


def _user(name: str) -> sa.Column:
    return sa.Column(name, sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"))


def upgrade() -> None:
    for name, type_ in DISPATCH_COLUMNS:
        op.add_column("dispatches", sa.Column(name, type_))
    # Trips recorded before this change were treated as in transit from departure.
    op.execute("UPDATE dispatches SET in_transit_at = dispatched_at WHERE status <> 'pending'")

    op.create_table(
        "delivery_orders",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("number", sa.String(20), nullable=False),
        sa.Column("customer", sa.String(120), nullable=False),
        sa.Column(
            "route_id",
            sa.Integer(),
            sa.ForeignKey("routes.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("weight_tonnes", sa.Numeric(6, 2), nullable=False),
        sa.Column(
            "priority",
            sa.Enum(
                "low",
                "normal",
                "high",
                "urgent",
                name="order_priority",
                native_enum=False,
                create_constraint=True,
                length=32,
            ),
            nullable=False,
        ),
        sa.Column("required_by", sa.DateTime(timezone=True)),
        sa.Column("notes", sa.Text()),
        sa.Column(
            "schedule_id",
            sa.Integer(),
            sa.ForeignKey("loading_schedules.id", ondelete="SET NULL"),
        ),
        sa.Column("cancelled_at", sa.DateTime(timezone=True)),
        sa.Column("cancel_reason", sa.String(255)),
        _user("created_by_id"),
        _at("created_at"),
        _at("updated_at"),
        sa.UniqueConstraint("number", name="uq_delivery_orders_number"),
        sa.UniqueConstraint("schedule_id", name="uq_delivery_orders_schedule_id"),
        sa.CheckConstraint("weight_tonnes > 0", name="weight_positive"),
        sa.CheckConstraint(
            "(cancelled_at IS NULL) = (cancel_reason IS NULL)", name="cancelled_has_reason"
        ),
    )
    op.create_table(
        "trip_notes",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "dispatch_id",
            sa.Integer(),
            sa.ForeignKey("dispatches.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("body", sa.String(500), nullable=False),
        _user("author_id"),
        _at("created_at"),
    )
    op.create_index("ix_trip_notes_dispatch_id", "trip_notes", ["dispatch_id"])


def downgrade() -> None:
    op.drop_table("trip_notes")
    op.drop_table("delivery_orders")
    for name, _ in reversed(DISPATCH_COLUMNS):
        op.drop_column("dispatches", name)
