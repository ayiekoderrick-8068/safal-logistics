"""Delivery orders and the dispatch board. Loading, dispatch and delivery themselves go
through the existing schedule and dispatch endpoints."""

from datetime import datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, Request, status
from sqlalchemy import exists, func, select
from sqlalchemy.orm import Session, joinedload

from ..audit import record_event
from ..db import get_db
from ..deps import get_current_user, require_roles
from ..models import (
    DeliveryOrder,
    LoadingBay,
    LoadingSchedule,
    Role,
    Route,
    ScheduleStatus,
    Truck,
    User,
)
from ..schemas_orders import AssignIn, Board, CancelIn, Candidate, OrderIn, OrderOut, Window
from ..services.compliance import dispatch_blockers
from ..services.operations import (
    cancel_schedule,
    check_schedule_conflicts,
    commit,
    conflict,
    invalid,
    local_today,
    not_found,
    utcnow,
)
from ..services.orders import (
    OPEN_BOOKINGS,
    PRIORITY_RANK,
    active_schedule,
    candidates,
    next_order_number,
    order_out,
    stage_of,
)

router = APIRouter(prefix="/api/orders", tags=["orders"])
Reader = Annotated[User, Depends(get_current_user)]
OpsWriter = Annotated[User, Depends(require_roles(Role.OPERATIONS))]
DB = Annotated[Session, Depends(get_db)]
DELIVERED_WINDOW = timedelta(hours=48)


def _get(db: Session, order_id: int, lock: bool = False) -> DeliveryOrder:
    if lock:
        db.execute(select(DeliveryOrder.id).where(DeliveryOrder.id == order_id).with_for_update())
    order = db.get(DeliveryOrder, order_id, populate_existing=lock)
    if order is None:
        raise not_found("Order")
    return order


def _route(db: Session, route_id: int) -> Route:
    route = db.get(Route, route_id)
    if route is None or not route.is_active:
        raise invalid("Route not found or inactive")
    return route


def _audit(db, request, user, order: DeliveryOrder, action: str, summary: str, changes=None):
    record_event(
        db,
        action=f"order.{action}",
        entity_type="delivery_order",
        entity_id=order.id,
        actor=user,
        request=request,
        summary=summary,
        changes=changes,
    )


@router.get("/board", response_model=Board)
def board(db: DB, _: Reader) -> Board:
    now = utcnow()
    rows = db.scalars(
        select(DeliveryOrder)
        .options(
            joinedload(DeliveryOrder.route),
            joinedload(DeliveryOrder.schedule)
            .joinedload(LoadingSchedule.truck)
            .joinedload(Truck.driver),
            joinedload(DeliveryOrder.schedule).joinedload(LoadingSchedule.bay),
            joinedload(DeliveryOrder.schedule).joinedload(LoadingSchedule.dispatch),
        )
        .where(DeliveryOrder.cancelled_at.is_(None))
    ).unique()

    def recent(order: DeliveryOrder) -> bool:
        if stage_of(order) != "delivered":
            return True
        return order.schedule.dispatch.actual_arrival_at >= now - DELIVERED_WINDOW

    orders = [order_out(o, now) for o in rows if recent(o)]
    orders.sort(
        key=lambda o: (
            PRIORITY_RANK[o.priority],
            o.required_by or datetime.max.replace(tzinfo=now.tzinfo),
            o.id,
        )
    )
    unlinked = db.scalar(
        select(func.count(LoadingSchedule.id)).where(
            LoadingSchedule.status.in_(OPEN_BOOKINGS),
            ~exists().where(DeliveryOrder.schedule_id == LoadingSchedule.id),
        )
    )
    return Board(
        orders=orders,
        unlinked_loads=unlinked or 0,
        delivered_window_hours=int(DELIVERED_WINDOW.total_seconds() // 3600),
    )


@router.post("", response_model=OrderOut, status_code=status.HTTP_201_CREATED)
def create_order(body: OrderIn, request: Request, db: DB, user: OpsWriter) -> OrderOut:
    route = _route(db, body.route_id)
    now = utcnow()
    if body.required_by and body.required_by < now:
        raise invalid("The required delivery time is in the past")
    order = DeliveryOrder(
        **body.model_dump(exclude={"route_id"}),
        route=route,
        number=next_order_number(db, local_today().year),
        created_by_id=user.id,
    )
    db.add(order)
    db.flush()
    _audit(db, request, user, order, "created", f"{order.number} for {order.customer}")
    commit(db)
    return order_out(order, now)


@router.patch("/{order_id}", response_model=OrderOut)
def update_order(
    order_id: int, body: OrderIn, request: Request, db: DB, user: OpsWriter
) -> OrderOut:
    order = _get(db, order_id, lock=True)
    if stage_of(order) != "pending":
        raise conflict("Only orders still waiting for a truck can be edited.")
    order.route = _route(db, body.route_id)
    for key, value in body.model_dump(exclude={"route_id"}).items():
        setattr(order, key, value)
    _audit(
        db, request, user, order, "updated", f"{order.number} updated", body.model_dump(mode="json")
    )
    commit(db)
    return order_out(order, utcnow())


@router.get("/{order_id}/candidates", response_model=list[Candidate])
def order_candidates(
    order_id: int, db: DB, _: OpsWriter, window: Annotated[Window, Depends()]
) -> list[Candidate]:
    return candidates(db, _get(db, order_id), window.start, window.end)


@router.post("/{order_id}/assign", response_model=OrderOut)
def assign(order_id: int, body: AssignIn, request: Request, db: DB, user: OpsWriter) -> OrderOut:
    order = _get(db, order_id, lock=True)
    if stage_of(order) != "pending":
        raise conflict(f"{order.number} already has a truck.")
    truck = db.get(Truck, body.truck_id)
    bay = db.get(LoadingBay, body.bay_id)
    if truck is None:
        raise invalid("Truck not found")
    if bay is None or not bay.is_active:
        raise invalid("Loading bay not found or inactive")
    if truck.capacity_tonnes < order.weight_tonnes:
        raise conflict(
            f"{truck.registration} carries {float(truck.capacity_tonnes):g} t; "
            f"{order.number} needs {float(order.weight_tonnes):g} t."
        )
    # Same gate as dispatch (documents, vehicle status, driver); it is re-checked at dispatch.
    if blockers := dispatch_blockers(db, truck, local_today()):
        raise conflict(f"{truck.registration} cannot be assigned: " + " ".join(blockers))
    if body.end < utcnow() - timedelta(hours=1):
        raise invalid("Cannot create a booking that ended in the past")
    check_schedule_conflicts(db, truck, bay, body.start, body.end)
    order.schedule = LoadingSchedule(
        truck=truck,
        bay=bay,
        scheduled_start=body.start,
        scheduled_end=body.end,
        status=ScheduleStatus.SCHEDULED,
        notes=f"{order.number} · {order.customer}",
        created_by_id=user.id,
    )
    db.flush()
    _audit(
        db,
        request,
        user,
        order,
        "assigned",
        f"{order.number} assigned to {truck.registration} at {bay.name}",
    )
    commit(db)
    return order_out(order, utcnow())


@router.post("/{order_id}/unassign", response_model=OrderOut)
def unassign(order_id: int, request: Request, db: DB, user: OpsWriter) -> OrderOut:
    order = _get(db, order_id, lock=True)
    schedule = active_schedule(order)
    if schedule is None:
        raise conflict(f"{order.number} has no truck assigned.")
    cancel_schedule(schedule)  # refuses once loading has started
    order.schedule = None
    _audit(db, request, user, order, "unassigned", f"{order.number} returned to pending")
    commit(db)
    return order_out(order, utcnow())


@router.post("/{order_id}/cancel", response_model=OrderOut)
def cancel_order(
    order_id: int, body: CancelIn, request: Request, db: DB, user: OpsWriter
) -> OrderOut:
    order = _get(db, order_id, lock=True)
    if order.cancelled_at:
        raise conflict(f"{order.number} is already cancelled.")
    if schedule := active_schedule(order):
        cancel_schedule(schedule)
        order.schedule = None
    order.cancelled_at, order.cancel_reason = utcnow(), body.reason
    _audit(db, request, user, order, "cancelled", f"{order.number} cancelled: {body.reason}")
    commit(db)
    return order_out(order, utcnow())
