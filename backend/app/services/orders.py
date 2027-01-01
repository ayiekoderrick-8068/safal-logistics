"""Delivery orders: derived board stage and rule-based truck matching."""

from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload

from ..models import (
    DeliveryOrder,
    DispatchStatus,
    LoadingSchedule,
    ScheduleStatus,
    Truck,
)
from ..schemas_ops import Ref
from ..schemas_orders import Candidate, OrderOut
from .compliance import dispatch_blockers
from .operations import local_today

OPEN_BOOKINGS = (
    ScheduleStatus.SCHEDULED,
    ScheduleStatus.ARRIVED,
    ScheduleStatus.LOADING,
    ScheduleStatus.LOADED,
)
PRIORITY_RANK = {"urgent": 0, "high": 1, "normal": 2, "low": 3}


def order_for_schedule(db: Session, schedule_id: int) -> DeliveryOrder | None:
    return db.scalar(select(DeliveryOrder).where(DeliveryOrder.schedule_id == schedule_id))


def active_schedule(order: DeliveryOrder) -> LoadingSchedule | None:
    """A booking cancelled from the Loading Bays page puts its order back to pending."""
    s = order.schedule
    return None if s is None or s.status == ScheduleStatus.CANCELLED else s


def stage_of(order: DeliveryOrder) -> str:
    if order.cancelled_at is not None:
        return "cancelled"
    s = active_schedule(order)
    if s is None:
        return "pending"
    if s.status == ScheduleStatus.SCHEDULED:
        return "assigned"
    d = s.dispatch
    if s.status != ScheduleStatus.DEPARTED or d is None:
        return "loading"
    return dispatch_stage(d)


def dispatch_stage(d) -> str:
    if d.status == DispatchStatus.DELIVERED:
        return "delivered"
    if d.status == DispatchStatus.CANCELLED:
        return "cancelled"
    return "in_transit" if d.in_transit_at else "dispatched"


def order_out(order: DeliveryOrder, now: datetime) -> OrderOut:
    s = active_schedule(order)
    d = s.dispatch if s else None
    stage = stage_of(order)
    arrived = d.actual_arrival_at if d else None
    driver = d.driver if d else s.truck.driver if s else None
    return OrderOut(
        id=order.id,
        number=order.number,
        customer=order.customer,
        route=Ref(id=order.route.id, label=order.route.label),
        weight_tonnes=float(order.weight_tonnes),
        priority=order.priority,
        required_by=order.required_by,
        notes=order.notes,
        stage=stage,
        overdue=bool(
            order.required_by and stage != "cancelled" and (arrived or now) > order.required_by
        ),
        truck=Ref(id=s.truck.id, label=s.truck.registration) if s else None,
        driver_name=driver.full_name if driver else None,
        bay_name=s.bay.name if s else None,
        schedule_id=s.id if s else None,
        schedule_status=s.status.value if s else None,
        dispatch_id=d.id if d else None,
        load_ref=d.load_ref if d else None,
        cancel_reason=order.cancel_reason,
    )


def candidates(
    db: Session, order: DeliveryOrder, start: datetime, end: datetime
) -> list[Candidate]:
    """Every truck with the reasons it cannot take the order. The suggestion is a plain rule:
    the smallest eligible truck that fits the weight."""
    booked = set(
        db.scalars(
            select(LoadingSchedule.truck_id).where(
                LoadingSchedule.status.in_(OPEN_BOOKINGS),
                LoadingSchedule.scheduled_start < end,
                LoadingSchedule.scheduled_end > start,
            )
        )
    )
    today = local_today()
    rows = []
    for truck in db.scalars(select(Truck).options(joinedload(Truck.driver))):
        reasons = dispatch_blockers(db, truck, today)
        if truck.capacity_tonnes < order.weight_tonnes:
            reasons.insert(0, f"Capacity {float(truck.capacity_tonnes):g} t is too small.")
        if truck.id in booked:
            reasons.append("Already booked for an overlapping time.")
        rows.append(
            Candidate(
                truck=Ref(id=truck.id, label=truck.registration),
                capacity_tonnes=float(truck.capacity_tonnes),
                driver_name=truck.driver.full_name if truck.driver else None,
                eligible=not reasons,
                reasons=reasons,
            )
        )
    rows.sort(key=lambda c: (not c.eligible, c.capacity_tonnes, c.truck.label))
    if rows and rows[0].eligible:
        rows[0].suggested = True
    return rows


def next_order_number(db: Session, year: int) -> str:
    # Serialised so concurrent creations cannot take the same number.
    db.execute(select(func.pg_advisory_xact_lock(func.hashtext("delivery_order_number"))))
    prefix = f"ORD-{year}-"
    last = db.scalar(
        select(func.max(DeliveryOrder.number)).where(DeliveryOrder.number.like(f"{prefix}%"))
    )
    return f"{prefix}{int(last[-5:]) + 1 if last else 1:05d}"
