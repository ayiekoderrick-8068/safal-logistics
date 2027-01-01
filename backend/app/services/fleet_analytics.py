"""Fleet-wide figures for a period and the one before it, from recorded operations.

Definitions (shown to the user as well):
- completed deliveries: trips whose arrival falls in the period;
- utilisation: truck-days with a departure, as a share of all trucks x days;
- distance: odometer difference when both readings exist, otherwise route distance."""

from collections import Counter, defaultdict
from datetime import date, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload

from ..config import get_settings
from ..models import (
    DelayIncident,
    DeliveryOrder,
    Dispatch,
    DispatchStatus,
    FuelRecord,
    LoadingSchedule,
    Truck,
    TruckStatus,
    VehicleServiceRecord,
)
from ..models_maintenance import StockMovement, WorkOrder
from . import maintenance_analytics
from .compliance import maintenance_blockers
from .dashboard import local_bounds
from .drivers import is_late
from .operations import utcnow
from .orders import stage_of


def _pct(part: float, whole: float) -> float | None:
    return round(100 * part / whole, 1) if whole else None


def snapshot(db: Session, truck_id: int | None) -> dict[str, int]:
    """Right now, independent of the period."""
    query = select(Truck)
    if truck_id:
        query = query.where(Truck.id == truck_id)
    trucks = db.scalars(query).all()
    held = {t.id for t in trucks if t.status == TruckStatus.MAINTENANCE or maintenance_blockers(t)}
    orders = db.scalars(
        select(DeliveryOrder)
        .options(joinedload(DeliveryOrder.schedule).joinedload(LoadingSchedule.dispatch))
        .where(DeliveryOrder.cancelled_at.is_(None))
    ).unique()
    pending = sum(
        stage_of(o) != "delivered"
        and (not truck_id or (o.schedule is not None and o.schedule.truck_id == truck_id))
        for o in orders
    )
    return {
        "fleet_size": len(trucks),
        "available": sum(t.status == TruckStatus.AVAILABLE and t.id not in held for t in trucks),
        "in_transit": sum(t.status == TruckStatus.IN_TRANSIT for t in trucks),
        "under_maintenance": len(held),
        "pending_deliveries": pending,
    }


def period(
    db: Session, start: date, end: date, truck_id: int | None, include_costs: bool
) -> dict[str, Any]:
    tz = get_settings().tz
    s, e = local_bounds(start, end, tz)
    now = utcnow()
    days = (end - start).days + 1
    trucks = {
        t.id: t
        for t in db.scalars(select(Truck).order_by(Truck.registration))
        if not truck_id or t.id == truck_id
    }

    def trips(column):
        return db.scalars(
            select(Dispatch)
            .options(joinedload(Dispatch.route))
            .where(
                column >= s,
                column < e,
                Dispatch.truck_id.in_(trucks),
                Dispatch.status != DispatchStatus.CANCELLED,
            )
        ).all()

    delivered = [
        d for d in trips(Dispatch.actual_arrival_at) if d.status == DispatchStatus.DELIVERED
    ]
    worked: dict[int, set[date]] = defaultdict(set)
    for d in trips(Dispatch.dispatched_at):
        worked[d.truck_id].add(d.dispatched_at.astimezone(tz).date())

    rows: dict[int, dict[str, Any]] = {
        tid: {
            "truck_id": tid,
            "truck": t.registration,
            "deliveries": 0,
            "late": 0,
            "distance_km": 0.0,
            "fuel_cost": 0.0,
            "maintenance_cost": 0.0,
            "downtime_minutes": 0,
        }
        for tid, t in trucks.items()
    }
    # Daily up to a month, weekly beyond, so charts stay readable.
    step = 1 if days <= 31 else 7
    buckets = [
        {
            "date": (start + timedelta(days=i)).isoformat(),
            "deliveries": 0,
            "late": 0,
            "fuel_cost": 0.0,
            "maintenance_cost": 0.0,
        }
        for i in range(0, days, step)
    ]

    def bucket(day: date) -> dict[str, Any]:
        return buckets[min(max((day - start).days // step, 0), len(buckets) - 1)]

    for d in delivered:
        row, slot = rows[d.truck_id], bucket(d.actual_arrival_at.astimezone(tz).date())
        late = is_late(d, now)
        km = (
            d.odometer_end_km - d.odometer_start_km
            if d.odometer_end_km is not None and d.odometer_start_km is not None
            else d.route.distance_km
        )
        row["deliveries"] += 1
        row["late"] += late
        row["distance_km"] += float(km)
        slot["deliveries"] += 1
        slot["late"] += late

    turnaround = db.execute(
        select(
            func.avg(
                func.extract("epoch", LoadingSchedule.departed_at - LoadingSchedule.arrival_at) / 60
            )
        ).where(
            LoadingSchedule.departed_at >= s,
            LoadingSchedule.departed_at < e,
            LoadingSchedule.arrival_at.is_not(None),
            LoadingSchedule.truck_id.in_(trucks),
        )
    ).scalar()

    if include_costs:
        for f in db.scalars(
            select(FuelRecord).where(
                FuelRecord.filled_at >= s,
                FuelRecord.filled_at < e,
                FuelRecord.truck_id.in_(trucks),
            )
        ):
            rows[f.truck_id]["fuel_cost"] += float(f.total_cost)
            bucket(f.filled_at.astimezone(tz).date())["fuel_cost"] += float(f.total_cost)
        for r in db.scalars(
            select(VehicleServiceRecord).where(
                VehicleServiceRecord.performed_on >= start,
                VehicleServiceRecord.performed_on <= end,
                VehicleServiceRecord.truck_id.in_(trucks),
            )
        ):
            rows[r.truck_id]["maintenance_cost"] += float(r.cost)
            bucket(r.performed_on)["maintenance_cost"] += float(r.cost)
        by_equipment = {t.equipment_id: t.id for t in trucks.values() if t.equipment_id}
        for equipment_id, cost, at in db.execute(
            select(
                WorkOrder.equipment_id,
                -StockMovement.quantity * StockMovement.unit_cost,
                StockMovement.occurred_at,
            )
            .join(StockMovement, StockMovement.work_order_id == WorkOrder.id)
            .where(
                WorkOrder.equipment_id.in_(by_equipment),
                StockMovement.occurred_at >= s,
                StockMovement.occurred_at < e,
            )
        ):
            rows[by_equipment[equipment_id]]["maintenance_cost"] += float(cost or 0)
            bucket(at.astimezone(tz).date())["maintenance_cost"] += float(cost or 0)

    window = maintenance_analytics.make_window(start, end)
    downtime = {
        r["equipment_id"]: r["downtime_minutes"]
        for r in maintenance_analytics.per_equipment(db, window)
    }
    for tid, t in trucks.items():
        row = rows[tid]
        row["downtime_minutes"] = downtime.get(t.equipment_id, 0)
        row["utilisation_pct"] = _pct(len(worked.get(tid, ())), days)
        row["on_time_pct"] = _pct(row["deliveries"] - row["late"], row["deliveries"])
        row["distance_km"] = round(row["distance_km"], 1)

    causes = Counter(
        c.value
        for c in db.scalars(
            select(DelayIncident.cause)
            .outerjoin(Dispatch, Dispatch.id == DelayIncident.dispatch_id)
            .outerjoin(LoadingSchedule, LoadingSchedule.id == DelayIncident.schedule_id)
            .where(
                DelayIncident.occurred_at >= s,
                DelayIncident.occurred_at < e,
                func.coalesce(Dispatch.truck_id, LoadingSchedule.truck_id).in_(trucks),
            )
        )
    )
    total = sum(r["deliveries"] for r in rows.values())
    late = sum(r["late"] for r in rows.values())
    totals = {
        "completed_deliveries": total,
        "on_time_pct": _pct(total - late, total),
        "utilisation_pct": _pct(sum(len(v) for v in worked.values()), len(trucks) * days),
        "avg_turnaround_minutes": round(float(turnaround), 1) if turnaround is not None else None,
        "distance_km": round(sum(r["distance_km"] for r in rows.values()), 1),
        "fuel_cost": sum(r["fuel_cost"] for r in rows.values()) if include_costs else None,
        "maintenance_cost": (
            sum(r["maintenance_cost"] for r in rows.values()) if include_costs else None
        ),
        "downtime_minutes": sum(r["downtime_minutes"] for r in rows.values()),
    }
    if not include_costs:
        for r in rows.values():
            r["fuel_cost"] = r["maintenance_cost"] = None
        for b in buckets:
            b["fuel_cost"] = b["maintenance_cost"] = None
    return {
        "totals": totals,
        "trend": buckets,
        "bucket_days": step,
        "trucks": list(rows.values()),
        "causes": dict(causes),
    }
