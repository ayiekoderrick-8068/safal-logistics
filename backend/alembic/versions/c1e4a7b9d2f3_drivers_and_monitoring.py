"""driver profile fields, availability, incidents and per-trip driver

Revision ID: c1e4a7b9d2f3
Revises: b9d3f6a8c0e2
"""

import sqlalchemy as sa

from alembic import op

revision = "c1e4a7b9d2f3"
down_revision = "b9d3f6a8c0e2"
branch_labels = None
depends_on = None

PROFILE_COLUMNS = (
    ("licence_class", 20),
    ("email", 120),
    ("emergency_contact_name", 120),
    ("emergency_contact_phone", 30),
)


def _enum(name: str, *values: str) -> sa.Enum:
    return sa.Enum(*values, name=name, native_enum=False, create_constraint=True, length=32)


def _at(name: str) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False)


def upgrade() -> None:
    for name, length in PROFILE_COLUMNS:
        op.add_column("drivers", sa.Column(name, sa.String(length)))
    op.add_column(
        "drivers",
        sa.Column(
            "availability",
            _enum("driver_availability", "available", "off_duty", "on_leave"),
            nullable=False,
            server_default="available",
        ),
    )
    op.add_column("dispatches", sa.Column("driver_id", sa.Integer()))
    op.create_foreign_key(
        "fk_dispatches_driver_id_drivers",
        "dispatches",
        "drivers",
        ["driver_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_index("ix_dispatches_driver_id", "dispatches", ["driver_id"])
    # Attribute past trips from the assignment history; unknown stays NULL.
    op.execute(
        """
        UPDATE dispatches d SET driver_id = a.driver_id FROM driver_assignments a
        WHERE a.truck_id = d.truck_id AND d.dispatched_at >= a.assigned_at
          AND (a.released_at IS NULL OR d.dispatched_at < a.released_at)
        """
    )
    op.create_table(
        "driver_incidents",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "driver_id",
            sa.Integer(),
            sa.ForeignKey("drivers.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "dispatch_id", sa.Integer(), sa.ForeignKey("dispatches.id", ondelete="SET NULL")
        ),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "type",
            _enum(
                "driver_incident_type",
                "accident",
                "traffic_violation",
                "cargo_damage",
                "complaint",
                "other",
            ),
            nullable=False,
        ),
        sa.Column("severity", _enum("incident_severity", "low", "medium", "high"), nullable=False),
        sa.Column("description", sa.String(500), nullable=False),
        sa.Column("resolved_at", sa.DateTime(timezone=True)),
        sa.Column("resolution", sa.String(500)),
        sa.Column("reported_by_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL")),
        _at("created_at"),
        _at("updated_at"),
        sa.CheckConstraint(
            "(resolved_at IS NULL) = (resolution IS NULL)", name="resolution_complete"
        ),
    )
    op.create_index("ix_driver_incidents_driver_id", "driver_incidents", ["driver_id"])


def downgrade() -> None:
    op.drop_table("driver_incidents")
    op.drop_index("ix_dispatches_driver_id", "dispatches")
    op.drop_constraint("fk_dispatches_driver_id_drivers", "dispatches", type_="foreignkey")
    op.drop_column("dispatches", "driver_id")
    op.drop_column("drivers", "availability")
    for name, _ in reversed(PROFILE_COLUMNS):
        op.drop_column("drivers", name)
