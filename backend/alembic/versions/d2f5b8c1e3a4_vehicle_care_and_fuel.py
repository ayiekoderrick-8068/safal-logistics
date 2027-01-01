"""vehicles in the maintenance register, service plans and records, fuel

Revision ID: d2f5b8c1e3a4
Revises: c1e4a7b9d2f3
"""

import sqlalchemy as sa

from alembic import op

revision = "d2f5b8c1e3a4"
down_revision = "c1e4a7b9d2f3"
branch_labels = None
depends_on = None

OLD_ALERTS = (
    "document_expiring",
    "document_expired",
    "document_missing",
    "inspection_due",
    "maintenance_required",
    "loading_over_target",
    "missed_dispatch",
    "delivery_overdue",
    "incident_unresolved",
)
NEW_ALERTS = (*OLD_ALERTS, "service_due", "service_overdue", "vehicle_fault", "fuel_anomaly")
OLD_CATEGORIES = (
    "conveyor",
    "motor",
    "compressor",
    "hydraulic_system",
    "pump",
    "production_machine",
    "generator",
    "electrical",
    "other",
)
NEW_CATEGORIES = (*OLD_CATEGORIES, "vehicle")


def _check(table: str, name: str, column: str, values: tuple[str, ...]) -> None:
    quoted = ", ".join(f"'{v}'" for v in values)
    op.drop_constraint(op.f(name), table, type_="check")
    op.create_check_constraint(op.f(name), table, f"{column} IN ({quoted})")


def _created() -> sa.Column:
    return sa.Column(
        "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
    )


def _truck(ondelete: str = "CASCADE") -> sa.Column:
    return sa.Column(
        "truck_id", sa.Integer(), sa.ForeignKey("trucks.id", ondelete=ondelete), nullable=False
    )


def upgrade() -> None:
    _check("alerts", "ck_alerts_alert_type", "alert_type", NEW_ALERTS)
    _check("equipment", "ck_equipment_equipment_category", "category", NEW_CATEGORIES)
    op.add_column("trucks", sa.Column("equipment_id", sa.Integer()))
    op.create_foreign_key(
        "fk_trucks_equipment_id_equipment",
        "trucks",
        "equipment",
        ["equipment_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_unique_constraint("uq_trucks_equipment_id", "trucks", ["equipment_id"])

    op.create_table(
        "vehicle_service_plans",
        sa.Column("id", sa.Integer(), primary_key=True),
        _truck(),
        sa.Column("title", sa.String(120), nullable=False),
        sa.Column("interval_km", sa.Integer()),
        sa.Column("interval_days", sa.Integer()),
        sa.Column("last_done_on", sa.Date(), nullable=False),
        sa.Column("last_done_km", sa.Numeric(10, 1)),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        _created(),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "interval_km IS NOT NULL OR interval_days IS NOT NULL", name="has_interval"
        ),
        sa.CheckConstraint(
            "interval_km IS NULL OR last_done_km IS NOT NULL", name="km_has_baseline"
        ),
    )
    op.create_index("ix_vehicle_service_plans_truck_id", "vehicle_service_plans", ["truck_id"])
    op.create_table(
        "vehicle_service_records",
        sa.Column("id", sa.Integer(), primary_key=True),
        _truck(),
        sa.Column(
            "plan_id",
            sa.Integer(),
            sa.ForeignKey("vehicle_service_plans.id", ondelete="SET NULL"),
        ),
        sa.Column("performed_on", sa.Date(), nullable=False),
        sa.Column("odometer_km", sa.Numeric(10, 1)),
        sa.Column("description", sa.String(500), nullable=False),
        sa.Column("vendor", sa.String(120)),
        sa.Column("cost", sa.Numeric(12, 2), nullable=False),
        sa.Column("recorded_by_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL")),
        _created(),
        sa.CheckConstraint("cost >= 0", name="cost_non_negative"),
    )
    op.create_index("ix_vehicle_service_records_truck_id", "vehicle_service_records", ["truck_id"])
    op.create_table(
        "fuel_records",
        sa.Column("id", sa.Integer(), primary_key=True),
        _truck(),
        sa.Column("driver_id", sa.Integer(), sa.ForeignKey("drivers.id", ondelete="SET NULL")),
        sa.Column("filled_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("litres", sa.Numeric(8, 2), nullable=False),
        sa.Column("total_cost", sa.Numeric(12, 2), nullable=False),
        sa.Column("odometer_km", sa.Numeric(10, 1), nullable=False),
        sa.Column("full_tank", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("station", sa.String(120)),
        sa.Column("notes", sa.String(255)),
        sa.Column("recorded_by_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL")),
        _created(),
        sa.UniqueConstraint("truck_id", "filled_at", name="uq_fuel_records_truck_time"),
        sa.CheckConstraint("litres > 0", name="litres_positive"),
        sa.CheckConstraint("total_cost >= 0", name="cost_non_negative"),
        sa.CheckConstraint("odometer_km >= 0", name="odometer_non_negative"),
    )


def downgrade() -> None:
    op.drop_table("fuel_records")
    op.drop_table("vehicle_service_records")
    op.drop_table("vehicle_service_plans")
    op.drop_constraint("uq_trucks_equipment_id", "trucks", type_="unique")
    op.drop_constraint("fk_trucks_equipment_id_equipment", "trucks", type_="foreignkey")
    op.drop_column("trucks", "equipment_id")
    # Rows using the new values would violate the old checks.
    op.execute(
        "DELETE FROM alerts WHERE alert_type IN "
        "('service_due', 'service_overdue', 'vehicle_fault', 'fuel_anomaly')"
    )
    op.execute("UPDATE equipment SET category = 'other' WHERE category = 'vehicle'")
    _check("equipment", "ck_equipment_equipment_category", "category", OLD_CATEGORIES)
    _check("alerts", "ck_alerts_alert_type", "alert_type", OLD_ALERTS)
