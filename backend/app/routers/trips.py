"""A trip is a dispatch seen over time: its timeline, notes and transit confirmation."""

from typing import Annotated

from fastapi import APIRouter, Depends, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from ..audit import record_event
from ..config import get_settings
from ..db import get_db
from ..deps import get_current_user, require_roles
from ..models import (
    DelayIncident,
    Dispatch,
    DispatchStatus,
    Role,
    TripNote,
    Truck,
    User,
)
from ..schemas_ops import Ref
from ..schemas_orders import NoteIn, TimelineEntry, TripDetail
from ..services.operations import commit, conflict, not_found, utcnow
from ..services.orders import dispatch_stage, order_for_schedule

router = APIRouter(prefix="/api/dispatches", tags=["trips"])
Reader = Annotated[User, Depends(get_current_user)]
OpsWriter = Annotated[User, Depends(require_roles(Role.OPERATIONS))]
DB = Annotated[Session, Depends(get_db)]


def _get(db: Session, dispatch_id: int) -> Dispatch:
    d = db.get(
        Dispatch,
        dispatch_id,
        options=[
            joinedload(Dispatch.truck).joinedload(Truck.driver),
            joinedload(Dispatch.route),
            joinedload(Dispatch.schedule),
        ],
    )
    if d is None:
        raise not_found("Dispatch")
    return d


@router.get("/{dispatch_id}/trip", response_model=TripDetail)
def trip(dispatch_id: int, db: DB, _: Reader) -> TripDetail:
    d = _get(db, dispatch_id)
    s = d.schedule
    order = order_for_schedule(db, s.id) if s else None
    entries: list[TimelineEntry] = []

    def add(at, kind: str, label: str, detail: str | None = None) -> None:
        if at is not None:
            entries.append(TimelineEntry(at=at, kind=kind, label=label, detail=detail))

    if order:
        add(order.created_at, "order", f"Order {order.number} created", order.customer)
    if s:
        add(s.created_at, "booking", "Loading booked")
        add(s.arrival_at, "arrival", "Truck arrived at bay")
        add(s.loading_started_at, "loading", "Loading started")
        add(s.loading_finished_at, "loading", "Loading finished")
    add(d.dispatched_at, "dispatch", "Dispatched", d.load_ref)
    add(d.in_transit_at, "transit", "In transit")
    for i in db.scalars(select(DelayIncident).where(DelayIncident.dispatch_id == d.id)):
        add(i.occurred_at, "delay", f"Delay: {i.cause.value.replace('_', ' ')}", i.description)
        add(i.resolved_at, "resolved", "Delay resolved", i.resolution_notes)
    for n in db.scalars(
        select(TripNote).options(joinedload(TripNote.author)).where(TripNote.dispatch_id == d.id)
    ):
        add(n.created_at, "note", f"Note by {n.author.full_name if n.author else 'removed user'}",
            n.body)  # fmt: skip
    add(
        d.actual_arrival_at,
        "delivered",
        "Delivered",
        f"Received by {d.received_by}" if d.received_by else None,
    )
    entries.sort(key=lambda e: e.at)

    end = d.actual_arrival_at or utcnow()
    late = max(0, int((end - d.expected_arrival_at).total_seconds() // 60))
    driver = d.truck.driver
    travelled = None
    if d.odometer_start_km is not None and d.odometer_end_km is not None:
        travelled = float(d.odometer_end_km - d.odometer_start_km)
    return TripDetail(
        id=d.id,
        load_ref=d.load_ref,
        stage=dispatch_stage(d),
        truck=Ref(id=d.truck.id, label=d.truck.registration),
        driver_name=driver.full_name if driver else None,
        route=Ref(id=d.route.id, label=d.route.label),
        order=Ref(id=order.id, label=order.number) if order else None,
        customer=order.customer if order else None,
        dispatched_at=d.dispatched_at,
        expected_arrival_at=d.expected_arrival_at,
        actual_arrival_at=d.actual_arrival_at,
        late_minutes=late,
        is_late=late > get_settings().delay_grace_minutes,
        planned_distance_km=float(d.route.distance_km),
        travelled_distance_km=travelled,
        received_by=d.received_by,
        delivery_note=d.delivery_note,
        notes=d.notes,
        timeline=entries,
    )


@router.post("/{dispatch_id}/confirm-transit", status_code=status.HTTP_204_NO_CONTENT)
def confirm_in_transit(dispatch_id: int, request: Request, db: DB, user: OpsWriter) -> None:
    d = _get(db, dispatch_id)
    if d.status != DispatchStatus.IN_TRANSIT or d.in_transit_at is not None:
        raise conflict(f"{d.load_ref} is not waiting for transit confirmation.")
    d.in_transit_at = utcnow()
    record_event(
        db,
        action="dispatch.in_transit",
        entity_type="dispatch",
        entity_id=d.id,
        actor=user,
        request=request,
        summary=f"{d.load_ref} confirmed in transit",
    )
    commit(db)


@router.post("/{dispatch_id}/notes", status_code=status.HTTP_204_NO_CONTENT)
def add_note(dispatch_id: int, body: NoteIn, request: Request, db: DB, user: OpsWriter) -> None:
    d = _get(db, dispatch_id)
    db.add(TripNote(dispatch_id=d.id, body=body.body.strip(), author_id=user.id))
    record_event(
        db,
        action="dispatch.note_added",
        entity_type="dispatch",
        entity_id=d.id,
        actor=user,
        request=request,
        summary=f"Note added to {d.load_ref}",
    )
    commit(db)
