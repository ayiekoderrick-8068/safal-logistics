"""Delivery monitoring: open trips against their ETA, and orders likely to miss their
deadline. Both are fixed rules over recorded times, not predictions."""

from datetime import datetime, time, timedelta
from typing import Annotated
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload

from ..config import get_settings
from ..db import get_db
from ..deps import get_current_user
from ..models import (
    DelayIncident,
    DeliveryOrder,
    Dispatch,
    DispatchStatus,
    IncidentStatus,
    LoadingSchedule,
    Role,
    Truck,
    User,
    VehiclePosition,
)
from ..schemas_drivers import ActiveDelivery, Monitor, RiskOrder
from ..schemas_ops import Ref
from ..services.drivers import is_late, late_minutes
from ..services.operations import local_today, utcnow
from ..services.orders import active_schedule, stage_of

router = APIRouter(prefix="/api/deliveries", tags=["deliveries"])
Reader = Annotated[User, Depends(get_current_user)]
DB = Annotated[Session, Depends(get_db)]
DUE_SOON = timedelta(minutes=60)
AT_RISK_WINDOW = timedelta(hours=24)
_LOCATION_ROLES = (Role.ADMIN, Role.OPERATIONS, Role.FLEET_MANAGER, Role.COMPLIANCE)


def _state(d: Dispatch, now: datetime) -> str:
    if is_late(d, now):
        return "late"
    return "due_soon" if d.expected_arrival_at - now <= DUE_SOON else "on_time"


def _risk(order: DeliveryOrder, now: datetime) -> str | None:
    stage = stage_of(order)
    if stage in ("delivered", "cancelled") or order.required_by is None:
        return None
    if order.required_by < now:
        return "Deadline has passed."
    if stage in ("dispatched", "in_transit"):
        eta = active_schedule(order).dispatch.expected_arrival_at
        if eta > order.required_by:
            return "Expected arrival is after the deadline."
        overdue = eta < now and order.required_by - now <= AT_RISK_WINDOW
        return "Past its expected arrival with the deadline close." if overdue else None
    if order.required_by - now > AT_RISK_WINDOW:
        return None
    travel = timedelta(minutes=order.route.expected_duration_minutes)
    if now + travel > order.required_by:
        return "Not enough travel time left before the deadline."
    return "Due within 24 hours and not yet assigned." if stage == "pending" else None


@router.get("/monitor", response_model=Monitor)
def monitor(db: DB, user: Reader) -> Monitor:
    now = utcnow()
    trips = db.scalars(
        select(Dispatch)
        .options(
            joinedload(Dispatch.truck), joinedload(Dispatch.driver), joinedload(Dispatch.route)
        )
        .where(Dispatch.status == DispatchStatus.IN_TRANSIT)
        .order_by(Dispatch.expected_arrival_at)
    ).all()
    orders = (
        db.scalars(
            select(DeliveryOrder)
            .options(
                joinedload(DeliveryOrder.route),
                joinedload(DeliveryOrder.schedule).joinedload(LoadingSchedule.dispatch),
                joinedload(DeliveryOrder.schedule)
                .joinedload(LoadingSchedule.truck)
                .joinedload(Truck.driver),
            )
            .where(DeliveryOrder.cancelled_at.is_(None))
            .order_by(DeliveryOrder.required_by)
        )
        .unique()
        .all()
    )
    by_schedule = {o.schedule_id: o for o in orders if o.schedule_id}
    ids = [d.id for d in trips]
    delays = dict(
        db.execute(
            select(DelayIncident.dispatch_id, func.count())
            .where(
                DelayIncident.dispatch_id.in_(ids), DelayIncident.status != IncidentStatus.RESOLVED
            )
            .group_by(DelayIncident.dispatch_id)
        ).all()
    )
    seen: dict[int, datetime] = {}
    if user.role in _LOCATION_ROLES:
        seen = dict(
            db.execute(
                select(Dispatch.id, func.max(VehiclePosition.recorded_at))
                .join(
                    VehiclePosition,
                    (VehiclePosition.truck_id == Dispatch.truck_id)
                    & (VehiclePosition.recorded_at >= Dispatch.dispatched_at),
                )
                .where(Dispatch.id.in_(ids))
                .group_by(Dispatch.id)
            ).all()
        )
    active = []
    for d in trips:
        order = by_schedule.get(d.schedule_id)
        active.append(
            ActiveDelivery(
                id=d.id,
                load_ref=d.load_ref,
                order_number=order.number if order else None,
                customer=order.customer if order else None,
                truck=Ref(id=d.truck.id, label=d.truck.registration),
                driver=Ref(id=d.driver.id, label=d.driver.full_name) if d.driver else None,
                route=d.route.label,
                dispatched_at=d.dispatched_at,
                expected_arrival_at=d.expected_arrival_at,
                confirmed_in_transit=d.in_transit_at is not None,
                state=_state(d, now),
                late_minutes=late_minutes(d, now),
                open_delays=delays.get(d.id, 0),
                last_position_at=seen.get(d.id),
            )
        )
    active.sort(
        key=lambda a: (("late", "due_soon", "on_time").index(a.state), a.expected_arrival_at)
    )

    midnight = datetime.combine(local_today(), time.min, tzinfo=ZoneInfo(get_settings().timezone))
    today = db.scalars(
        select(Dispatch).where(
            Dispatch.status == DispatchStatus.DELIVERED, Dispatch.actual_arrival_at >= midnight
        )
    ).all()
    return Monitor(
        active=active,
        at_risk=[
            RiskOrder(
                id=o.id,
                number=o.number,
                customer=o.customer,
                stage=stage_of(o),
                required_by=o.required_by,
                reason=reason,
            )
            for o in orders
            if (reason := _risk(o, now))
        ],
        delivered_today=len(today),
        on_time_today=sum(not is_late(d, now) for d in today),
    )
