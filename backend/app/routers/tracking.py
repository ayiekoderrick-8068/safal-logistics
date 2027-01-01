"""Fleet command centre, position history, site coordinates and tracking devices."""

import secrets
from datetime import timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from ..audit import record_event
from ..db import get_db
from ..deps import get_current_user, require_roles
from ..models import (
    Dispatch,
    DispatchStatus,
    PositionSource,
    Role,
    Route,
    Site,
    TrackingDevice,
    Truck,
    TruckStatus,
    User,
    VehiclePosition,
)
from ..schemas_tracking import (
    CommandCentre,
    DeviceCreated,
    DeviceIn,
    DeviceOut,
    DeviceUpdate,
    ManualFix,
    MapVehicle,
    PositionOut,
    SiteIn,
    SiteOut,
    TripOut,
)
from ..services.app_settings import is_sample_data
from ..services.compliance import maintenance_blockers
from ..services.operations import commit, conflict, not_found, not_in_future, utcnow
from ..services.tracking import (
    STALE_AFTER,
    add_fixes,
    confirm_transit,
    hash_key,
    latest_positions,
    map_status,
)

router = APIRouter(prefix="/api", tags=["tracking"])
Reader = Annotated[User, Depends(get_current_user)]
# Where a named driver has been is personal data: operational staff only.
HistoryReader = Annotated[
    User, Depends(require_roles(Role.OPERATIONS, Role.FLEET_MANAGER, Role.COMPLIANCE))
]
Dispatcher = Annotated[User, Depends(require_roles(Role.OPERATIONS, Role.FLEET_MANAGER))]
FleetWriter = Annotated[User, Depends(require_roles(Role.FLEET_MANAGER))]
DB = Annotated[Session, Depends(get_db)]


@router.get("/command-centre", response_model=CommandCentre)
def command_centre(db: DB, _: Reader) -> CommandCentre:
    now = utcnow()
    trucks = list(
        db.scalars(select(Truck).options(joinedload(Truck.driver)).order_by(Truck.registration))
    )
    positions = latest_positions(db, [t.id for t in trucks])
    trips = {
        d.truck_id: d
        for d in db.scalars(
            select(Dispatch)
            .options(joinedload(Dispatch.route))
            .where(Dispatch.status == DispatchStatus.IN_TRANSIT)
            .order_by(Dispatch.dispatched_at)
        )
    }
    vehicles, counts = [], {}
    for t in trucks:
        p, d = positions.get(t.id), trips.get(t.id)
        shown = map_status(t.status, p, now)
        if shown == TruckStatus.AVAILABLE.value and maintenance_blockers(t):
            shown = TruckStatus.MAINTENANCE.value
        counts[shown] = counts.get(shown, 0) + 1
        vehicles.append(
            MapVehicle(
                id=t.id,
                registration=t.registration,
                make=t.make,
                model=t.model,
                category=t.category,
                capacity_tonnes=float(t.capacity_tonnes),
                status=t.status,
                map_status=shown,
                driver_name=t.driver.full_name if t.driver else None,
                position=PositionOut.model_validate(p) if p else None,
                stale=p is not None and now - p.recorded_at > STALE_AFTER,
                trip=TripOut(
                    load_ref=d.load_ref,
                    origin=d.route.origin,
                    destination=d.route.destination,
                    dispatched_at=d.dispatched_at,
                    expected_arrival_at=d.expected_arrival_at,
                    is_delayed=d.is_delayed or now > d.expected_arrival_at,
                )
                if d
                else None,
            )
        )
    sites = list(db.scalars(select(Site).order_by(Site.name)))
    named = {n for row in db.execute(select(Route.origin, Route.destination)) for n in row}
    return CommandCentre(
        generated_at=now,
        stale_after_minutes=int(STALE_AFTER.total_seconds() // 60),
        vehicles=vehicles,
        sites=[SiteOut.model_validate(s) for s in sites],
        sites_without_coordinates=sorted(named - {s.name for s in sites}),
        counts=counts,
        sample_data=is_sample_data(db),
    )


def _truck(db: Session, truck_id: int) -> Truck:
    truck = db.get(Truck, truck_id)
    if truck is None:
        raise not_found("Truck")
    return truck


@router.get("/trucks/{truck_id}/positions", response_model=list[PositionOut])
def position_history(
    truck_id: int, db: DB, _: HistoryReader, hours: int = Query(24, ge=1, le=24 * 31)
) -> list[PositionOut]:
    _truck(db, truck_id)
    rows = db.scalars(
        select(VehiclePosition)
        .where(
            VehiclePosition.truck_id == truck_id,
            VehiclePosition.recorded_at >= utcnow() - timedelta(hours=hours),
        )
        .order_by(VehiclePosition.recorded_at.desc())
        .limit(2000)
    ).all()
    return [PositionOut.model_validate(p) for p in reversed(rows)]


@router.post(
    "/trucks/{truck_id}/positions",
    response_model=PositionOut,
    status_code=status.HTTP_201_CREATED,
)
def record_position(
    truck_id: int, body: ManualFix, request: Request, db: DB, user: Dispatcher
) -> PositionOut:
    truck = _truck(db, truck_id)
    at = not_in_future(body.recorded_at or utcnow(), "Position time")
    fix = {
        "truck_id": truck.id,
        "recorded_at": at,
        "latitude": body.latitude,
        "longitude": body.longitude,
        "source": PositionSource.MANUAL,
        "recorded_by_id": user.id,
        "note": body.note,
    }
    if not add_fixes(db, [fix]):
        raise conflict("A manual position for that time is already recorded.")
    confirm_transit(db, truck.id, at)
    record_event(
        db,
        action="position.recorded",
        entity_type="truck",
        entity_id=truck.id,
        actor=user,
        request=request,
        summary=f"Position of {truck.registration} entered manually",
    )
    commit(db)
    return PositionOut(
        latitude=body.latitude,
        longitude=body.longitude,
        recorded_at=at,
        speed_kmh=None,
        heading=None,
        source=PositionSource.MANUAL,
        note=body.note,
    )


@router.put("/sites", response_model=SiteOut)
def save_site(body: SiteIn, request: Request, db: DB, user: Dispatcher) -> SiteOut:
    """Create or move the coordinates of a named place."""
    site = db.scalar(select(Site).where(Site.name == body.name))
    if site is None:
        site = Site(name=body.name)
        db.add(site)
    site.latitude, site.longitude = body.latitude, body.longitude
    db.flush()
    record_event(
        db,
        action="site.saved",
        entity_type="site",
        entity_id=site.id,
        actor=user,
        request=request,
        summary=f"Coordinates saved for {site.name}",
        changes=body.model_dump(),
    )
    commit(db)
    return SiteOut.model_validate(site)


def _device_out(d: TrackingDevice) -> DeviceOut:
    return DeviceOut(
        id=d.id,
        name=d.name,
        truck_id=d.truck_id,
        registration=d.truck.registration,
        is_active=d.is_active,
        last_seen_at=d.last_seen_at,
    )


@router.get("/tracking-devices", response_model=list[DeviceOut])
def list_devices(db: DB, _: FleetWriter) -> list[DeviceOut]:
    query = select(TrackingDevice).options(joinedload(TrackingDevice.truck))
    return [_device_out(d) for d in db.scalars(query.order_by(TrackingDevice.name))]


@router.post("/tracking-devices", response_model=DeviceCreated, status_code=status.HTTP_201_CREATED)
def register_device(body: DeviceIn, request: Request, db: DB, user: FleetWriter) -> DeviceCreated:
    truck = _truck(db, body.truck_id)
    if db.scalar(select(TrackingDevice.id).where(TrackingDevice.name == body.name)):
        raise conflict("A device with that name already exists.")
    key = secrets.token_urlsafe(32)
    device = TrackingDevice(truck=truck, name=body.name, key_hash=hash_key(key))
    db.add(device)
    db.flush()
    record_event(
        db,
        action="tracking_device.registered",
        entity_type="tracking_device",
        entity_id=device.id,
        actor=user,
        request=request,
        summary=f"Tracking device {device.name} registered to {truck.registration}",
    )
    commit(db)
    return DeviceCreated(**_device_out(device).model_dump(), key=key)


@router.patch("/tracking-devices/{device_id}", response_model=DeviceOut)
def update_device(
    device_id: int, body: DeviceUpdate, request: Request, db: DB, user: FleetWriter
) -> DeviceOut:
    device = db.get(TrackingDevice, device_id)
    if device is None:
        raise not_found("Tracking device")
    device.is_active = body.is_active
    record_event(
        db,
        action="tracking_device.updated",
        entity_type="tracking_device",
        entity_id=device.id,
        actor=user,
        request=request,
        summary=f"Tracking device {device.name} {'enabled' if body.is_active else 'disabled'}",
    )
    commit(db)
    return _device_out(device)
