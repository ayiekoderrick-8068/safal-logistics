"""fleet tracking: vehicle profile, sites, devices, positions, truck booking constraint

Revision ID: a8c2e5f7b9d1
Revises: f7b1d4e5a6c8
"""

import sqlalchemy as sa

from alembic import op

revision = "a8c2e5f7b9d1"
down_revision = "f7b1d4e5a6c8"
branch_labels = None
depends_on = None

ACTIVE = "status IN ('scheduled', 'arrived', 'loading', 'loaded')"
ENUMS = {
    "category": (
        "vehicle_category",
        ("rigid", "tractor_unit", "tanker", "flatbed", "van", "pickup", "other"),
    ),
    "fuel_type": ("fuel_type", ("diesel", "petrol", "hybrid", "electric", "cng")),
    "condition": ("vehicle_condition", ("good", "fair", "poor")),
}
SOURCES = ("gps", "manual", "simulated")


def _enum(name: str, values: tuple[str, ...]) -> sa.Enum:
    return sa.Enum(*values, name=name, native_enum=False, create_constraint=True, length=32)


def _stamps() -> list[sa.Column]:
    return [
        sa.Column(n, sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False)
        for n in ("created_at", "updated_at")
    ]


def upgrade() -> None:
    clash = op.get_bind().scalar(
        sa.text(
            "SELECT a.truck_id FROM loading_schedules a JOIN loading_schedules b "
            "ON a.truck_id = b.truck_id AND a.id < b.id "
            "AND a.scheduled_start < b.scheduled_end AND b.scheduled_start < a.scheduled_end "
            f"WHERE a.{ACTIVE} AND b.{ACTIVE} LIMIT 1"
        )
    )
    if clash is not None:
        raise RuntimeError(
            f"Truck id {clash} has overlapping open loading bookings. "
            "Cancel or finish one of them, then run the migration again."
        )
    op.execute(
        "ALTER TABLE loading_schedules ADD CONSTRAINT ex_loading_schedules_truck_overlap "
        "EXCLUDE USING gist (truck_id WITH =, "
        f"tstzrange(scheduled_start, scheduled_end, '[)') WITH &&) WHERE ({ACTIVE})"
    )

    op.add_column("trucks", sa.Column("year", sa.Integer()))
    op.add_column("trucks", sa.Column("odometer_km", sa.Numeric(10, 1)))
    for column, (name, values) in ENUMS.items():
        op.add_column("trucks", sa.Column(column, sa.String(32)))
        quoted = ", ".join(f"'{v}'" for v in values)
        op.create_check_constraint(op.f(f"ck_trucks_{name}"), "trucks", f"{column} IN ({quoted})")
    op.create_check_constraint(
        op.f("ck_trucks_year_range"), "trucks", "year IS NULL OR year BETWEEN 1950 AND 2100"
    )
    op.create_check_constraint(
        op.f("ck_trucks_odometer_non_negative"),
        "trucks",
        "odometer_km IS NULL OR odometer_km >= 0",
    )

    op.create_table(
        "sites",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(80), nullable=False),
        sa.Column("latitude", sa.Float(), nullable=False),
        sa.Column("longitude", sa.Float(), nullable=False),
        *_stamps(),
        sa.UniqueConstraint("name", name="uq_sites_name"),
        sa.CheckConstraint("latitude BETWEEN -90 AND 90", name="latitude_range"),
        sa.CheckConstraint("longitude BETWEEN -180 AND 180", name="longitude_range"),
    )
    op.create_table(
        "tracking_devices",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "truck_id", sa.Integer(), sa.ForeignKey("trucks.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("name", sa.String(80), nullable=False),
        sa.Column("key_hash", sa.String(64), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("last_seen_at", sa.DateTime(timezone=True)),
        *_stamps(),
        sa.UniqueConstraint("name", name="uq_tracking_devices_name"),
        sa.UniqueConstraint("key_hash", name="uq_tracking_devices_key_hash"),
    )
    op.create_index("ix_tracking_devices_truck_id", "tracking_devices", ["truck_id"])
    op.create_table(
        "vehicle_positions",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column(
            "truck_id", sa.Integer(), sa.ForeignKey("trucks.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("recorded_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("latitude", sa.Float(), nullable=False),
        sa.Column("longitude", sa.Float(), nullable=False),
        sa.Column("speed_kmh", sa.Float()),
        sa.Column("heading", sa.Float()),
        sa.Column("source", _enum("position_source", SOURCES), nullable=False),
        sa.Column(
            "device_id", sa.Integer(), sa.ForeignKey("tracking_devices.id", ondelete="SET NULL")
        ),
        sa.Column("recorded_by_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("note", sa.String(255)),
        sa.UniqueConstraint("truck_id", "recorded_at", "source", name="uq_vehicle_positions_fix"),
        sa.CheckConstraint("latitude BETWEEN -90 AND 90", name="latitude_range"),
        sa.CheckConstraint("longitude BETWEEN -180 AND 180", name="longitude_range"),
        sa.CheckConstraint("speed_kmh IS NULL OR speed_kmh BETWEEN 0 AND 250", name="speed_range"),
        sa.CheckConstraint(
            "heading IS NULL OR (heading >= 0 AND heading < 360)", name="heading_range"
        ),
    )


def downgrade() -> None:
    op.drop_table("vehicle_positions")
    op.drop_table("tracking_devices")
    op.drop_table("sites")
    for name in ("odometer_non_negative", "year_range", *(n for n, _ in ENUMS.values())):
        op.drop_constraint(op.f(f"ck_trucks_{name}"), "trucks")
    for column in ("condition", "fuel_type", "category", "odometer_km", "year"):
        op.drop_column("trucks", column)
    op.execute("ALTER TABLE loading_schedules DROP CONSTRAINT ex_loading_schedules_truck_overlap")
