"""Driver profiles, availability, incidents and performance. All of it is personal data,
so viewers have no access (they still see names in the driver list)."""

from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from ..audit import record_event
from ..db import get_db
from ..deps import require_roles
from ..models import Dispatch, DispatchStatus, Driver, DriverIncident, Role, User
from ..schemas_drivers import (
    AvailabilityIn,
    DriverPerformance,
    DriverProfile,
    DriverUpdate,
    IncidentIn,
    IncidentOut,
    Performance,
    ResolveIn,
    TripRow,
)
from ..schemas_ops import DriverOut, Ref
from ..services.assignments import set_driver
from ..services.drivers import is_late, late_minutes, on_trip_driver_ids, since, summarise
from ..services.operations import commit, conflict, invalid, not_found, not_in_future, utcnow

router = APIRouter(prefix="/api", tags=["drivers"])
Personnel = Annotated[
    User, Depends(require_roles(Role.OPERATIONS, Role.FLEET_MANAGER, Role.COMPLIANCE))
]
FleetWriter = Annotated[User, Depends(require_roles(Role.FLEET_MANAGER))]
Rostering = Annotated[User, Depends(require_roles(Role.FLEET_MANAGER, Role.OPERATIONS))]
DB = Annotated[Session, Depends(get_db)]
Days = Annotated[int, Query(ge=7, le=365)]
MAX_TRIPS = 50


def _get(db: Session, driver_id: int, lock: bool = False) -> Driver:
    if lock:
        db.execute(select(Driver.id).where(Driver.id == driver_id).with_for_update())
    driver = db.get(Driver, driver_id, populate_existing=lock)
    if driver is None:
        raise not_found("Driver")
    return driver


def _out(db: Session, d: Driver) -> DriverOut:
    return DriverOut.model_validate(d).model_copy(
        update={
            "on_trip": d.id in on_trip_driver_ids(db),
            "truck_id": d.truck.id if d.truck else None,
            "truck_registration": d.truck.registration if d.truck else None,
        }
    )


def _audit(db, request, user, driver_id: int, action: str, summary: str, changes=None) -> None:
    record_event(
        db,
        action=f"driver.{action}",
        entity_type="driver",
        entity_id=driver_id,
        actor=user,
        request=request,
        summary=summary,
        changes=changes,
    )


def _incident_out(i: DriverIncident) -> IncidentOut:
    return IncidentOut(
        id=i.id,
        type=i.type,
        severity=i.severity,
        occurred_at=i.occurred_at,
        description=i.description,
        trip=Ref(id=i.dispatch.id, label=i.dispatch.load_ref) if i.dispatch else None,
        resolved_at=i.resolved_at,
        resolution=i.resolution,
    )


def _trips(db: Session, start, driver_id: int | None = None) -> list[Dispatch]:
    query = (
        select(Dispatch)
        .options(joinedload(Dispatch.route), joinedload(Dispatch.truck))
        .where(Dispatch.dispatched_at >= start, Dispatch.status != DispatchStatus.CANCELLED)
        .order_by(Dispatch.dispatched_at.desc())
    )
    if driver_id is not None:
        query = query.where(Dispatch.driver_id == driver_id)
    return list(db.scalars(query))


@router.get("/drivers/performance", response_model=list[DriverPerformance])
def performance(db: DB, _: Personnel, days: Days = 90) -> list[DriverPerformance]:
    now = utcnow()
    start = since(now, days)
    trips: dict[int, list[Dispatch]] = {}
    for d in _trips(db, start):
        trips.setdefault(d.driver_id, []).append(d)
    incidents: dict[int, int] = {}
    for driver_id in db.scalars(
        select(DriverIncident.driver_id).where(DriverIncident.occurred_at >= start)
    ):
        incidents[driver_id] = incidents.get(driver_id, 0) + 1
    rows = [
        DriverPerformance(
            driver=Ref(id=d.id, label=d.full_name),
            incidents=incidents.get(d.id, 0),
            **summarise(trips.get(d.id, []), now),
        )
        for d in db.scalars(select(Driver).where(Driver.is_active).order_by(Driver.full_name))
    ]
    return sorted(rows, key=lambda r: -r.trips)


@router.get("/drivers/{driver_id}", response_model=DriverProfile)
def profile(driver_id: int, db: DB, _: Personnel, days: Days = 90) -> DriverProfile:
    driver = _get(db, driver_id)
    now = utcnow()
    start = since(now, days)
    trips = _trips(db, start, driver.id)
    incidents = db.scalars(
        select(DriverIncident)
        .options(joinedload(DriverIncident.dispatch))
        .where(DriverIncident.driver_id == driver.id)
        .order_by(DriverIncident.occurred_at.desc())
    ).all()
    return DriverProfile(
        driver=_out(db, driver),
        days=days,
        performance=Performance(
            incidents=sum(i.occurred_at >= start for i in incidents), **summarise(trips, now)
        ),
        trips=[
            TripRow(
                id=d.id,
                load_ref=d.load_ref,
                route=d.route.label,
                truck=d.truck.registration,
                dispatched_at=d.dispatched_at,
                actual_arrival_at=d.actual_arrival_at,
                status=d.status.value,
                late_minutes=late_minutes(d, now),
                is_late=is_late(d, now),
            )
            for d in trips[:MAX_TRIPS]
        ],
        incidents=[_incident_out(i) for i in incidents],
    )


@router.patch("/drivers/{driver_id}", response_model=DriverOut)
def update_driver(
    driver_id: int, body: DriverUpdate, request: Request, db: DB, user: FleetWriter
) -> DriverOut:
    driver = _get(db, driver_id, lock=True)
    changed = [k for k, v in body.model_dump().items() if getattr(driver, k) != v]
    if not body.is_active and driver.is_active:
        if driver.id in on_trip_driver_ids(db):
            raise conflict(f"{driver.full_name} is on a trip; deactivate after delivery.")
        if driver.truck is not None:
            set_driver(db, driver.truck, None, user, note="Driver deactivated")
    for key, value in body.model_dump().items():
        setattr(driver, key, value)
    # Field names only: the audit log should not copy personal data.
    _audit(db, request, user, driver.id, "updated", f"Driver {driver.full_name} updated",
           {"fields": changed})  # fmt: skip
    commit(db)
    db.refresh(driver)
    return _out(db, driver)


@router.post("/drivers/{driver_id}/availability", response_model=DriverOut)
def set_availability(
    driver_id: int, body: AvailabilityIn, request: Request, db: DB, user: Rostering
) -> DriverOut:
    driver = _get(db, driver_id, lock=True)
    driver.availability = body.availability
    _audit(
        db,
        request,
        user,
        driver.id,
        "availability_changed",
        f"{driver.full_name} marked {body.availability.value.replace('_', ' ')}",
    )
    commit(db)
    return _out(db, driver)


@router.post(
    "/drivers/{driver_id}/incidents",
    response_model=IncidentOut,
    status_code=status.HTTP_201_CREATED,
)
def report_incident(
    driver_id: int, body: IncidentIn, request: Request, db: DB, user: Personnel
) -> IncidentOut:
    driver = _get(db, driver_id)
    not_in_future(body.occurred_at, "Incident time")
    if body.dispatch_id is not None:
        trip = db.get(Dispatch, body.dispatch_id)
        if trip is None or trip.driver_id != driver.id:
            raise invalid("That trip was not driven by this driver.")
    incident = DriverIncident(**body.model_dump(), driver_id=driver.id, reported_by_id=user.id)
    db.add(incident)
    db.flush()
    _audit(db, request, user, driver.id, "incident_reported",
           f"{body.type.value.replace('_', ' ')} reported for {driver.full_name}")  # fmt: skip
    commit(db)
    return _incident_out(incident)


@router.post("/driver-incidents/{incident_id}/resolve", response_model=IncidentOut)
def resolve_incident(
    incident_id: int, body: ResolveIn, request: Request, db: DB, user: Personnel
) -> IncidentOut:
    incident = db.get(DriverIncident, incident_id, with_for_update=True)
    if incident is None:
        raise not_found("Incident")
    if incident.resolved_at:
        raise conflict("That incident is already resolved.")
    incident.resolved_at, incident.resolution = utcnow(), body.resolution.strip()
    _audit(db, request, user, incident.driver_id, "incident_resolved", "Driver incident resolved")
    commit(db)
    return _incident_out(incident)
