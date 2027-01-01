"""Fuel purchases and consumption."""

from collections import defaultdict
from datetime import timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from ..audit import record_event
from ..config import get_settings
from ..db import get_db
from ..deps import require_roles
from ..models import Driver, FuelRecord, Role, Truck, User
from ..schemas_care import FuelIn, FuelMonth, FuelOverview, FuelRow, FuelVehicle
from ..schemas_ops import Ref
from ..services.operations import commit, conflict, invalid, not_found, not_in_future, utcnow
from ..services.vehicle_care import intervals_for

router = APIRouter(prefix="/api/fuel", tags=["fuel"])
Personnel = Annotated[
    User, Depends(require_roles(Role.OPERATIONS, Role.FLEET_MANAGER, Role.COMPLIANCE))
]
Writer = Annotated[User, Depends(require_roles(Role.FLEET_MANAGER, Role.OPERATIONS))]
FleetWriter = Annotated[User, Depends(require_roles(Role.FLEET_MANAGER))]
DB = Annotated[Session, Depends(get_db)]


def _ratio(a: float, b: float) -> float | None:
    return round(a / b, 2) if b else None


@router.get("", response_model=FuelOverview)
def overview(
    db: DB,
    _: Personnel,
    days: Annotated[int, Query(ge=7, le=365)] = 90,
    truck_id: int | None = None,
) -> FuelOverview:
    start = utcnow() - timedelta(days=days)
    query = (
        select(FuelRecord)
        .options(joinedload(FuelRecord.truck))
        .where(FuelRecord.filled_at >= start)
        .order_by(FuelRecord.filled_at.desc())
    )
    if truck_id is not None:
        query = query.where(FuelRecord.truck_id == truck_id)
    records = db.scalars(query).all()
    trucks = {r.truck_id: r.truck for r in records}
    # Intervals use all history so the first fill in the period still has a baseline.
    measured = {
        tid: [i for i in intervals_for(db, tid) if i.record.filled_at >= start] for tid in trucks
    }
    by_record = {i.record.id: i for items in measured.values() for i in items}
    drivers = dict(db.execute(select(Driver.id, Driver.full_name)).all())

    vehicles = []
    for tid, truck in trucks.items():
        mine = [r for r in records if r.truck_id == tid]
        items = measured[tid]
        distance = sum(i.distance_km for i in items)
        vehicles.append(
            FuelVehicle(
                truck=Ref(id=tid, label=truck.registration),
                litres=round(sum(float(r.litres) for r in mine), 2),
                cost=round(sum(float(r.total_cost) for r in mine), 2),
                distance_km=round(distance, 1),
                km_per_litre=_ratio(distance, sum(i.litres for i in items)),
                cost_per_km=_ratio(sum(i.cost for i in items), distance),
                unusual=sum(i.unusual for i in items),
            )
        )
    vehicles.sort(key=lambda v: v.truck.label)

    zone = get_settings().tz
    months: dict[str, list[float]] = defaultdict(lambda: [0.0, 0.0])
    for r in records:
        bucket = months[r.filled_at.astimezone(zone).strftime("%Y-%m")]
        bucket[0] += float(r.litres)
        bucket[1] += float(r.total_cost)

    everything = list(by_record.values())
    distance = sum(i.distance_km for i in everything)
    return FuelOverview(
        days=days,
        litres=round(sum(v.litres for v in vehicles), 2),
        cost=round(sum(v.cost for v in vehicles), 2),
        km_per_litre=_ratio(distance, sum(i.litres for i in everything)),
        cost_per_km=_ratio(sum(i.cost for i in everything), distance),
        vehicles=vehicles,
        months=[
            FuelMonth(month=m, litres=round(v[0], 2), cost=round(v[1], 2))
            for m, v in sorted(months.items())
        ],
        records=[
            FuelRow(
                id=r.id,
                truck=Ref(id=r.truck_id, label=r.truck.registration),
                driver_name=drivers.get(r.driver_id),
                filled_at=r.filled_at,
                litres=float(r.litres),
                total_cost=float(r.total_cost),
                odometer_km=float(r.odometer_km),
                full_tank=r.full_tank,
                station=r.station,
                km_per_litre=by_record[r.id].km_per_litre if r.id in by_record else None,
                unusual=r.id in by_record and by_record[r.id].unusual,
            )
            for r in records[:100]
        ],
    )


@router.post("", status_code=status.HTTP_201_CREATED)
def add_record(body: FuelIn, request: Request, db: DB, user: Writer) -> dict[str, int]:
    truck = db.get(Truck, body.truck_id, with_for_update=True)
    if truck is None:
        raise invalid("Truck not found")
    not_in_future(body.filled_at, "Fill time")
    mine = select(FuelRecord).where(FuelRecord.truck_id == truck.id)
    before = db.scalar(
        mine.where(FuelRecord.filled_at < body.filled_at).order_by(FuelRecord.filled_at.desc())
    )
    after = db.scalar(
        mine.where(FuelRecord.filled_at > body.filled_at).order_by(FuelRecord.filled_at)
    )
    if db.scalar(mine.where(FuelRecord.filled_at == body.filled_at)):
        raise conflict("A fill for that truck at that time is already recorded.")
    if before and body.odometer_km < before.odometer_km:
        raise invalid(f"Odometer is below the earlier fill ({before.odometer_km} km).")
    if after and body.odometer_km > after.odometer_km:
        raise invalid(f"Odometer is above a later fill ({after.odometer_km} km).")
    record = FuelRecord(**body.model_dump(), driver_id=truck.driver_id, recorded_by_id=user.id)
    db.add(record)
    if after is None and body.odometer_km > (truck.odometer_km or 0):
        truck.odometer_km = body.odometer_km
    db.flush()
    record_event(
        db,
        action="fuel.recorded",
        entity_type="fuel_record",
        entity_id=record.id,
        actor=user,
        request=request,
        summary=f"{body.litres} l for {truck.registration}",
    )
    commit(db)
    return {"id": record.id}


@router.delete("/{record_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_record(record_id: int, request: Request, db: DB, user: FleetWriter) -> None:
    record = db.get(FuelRecord, record_id, with_for_update=True)
    if record is None:
        raise not_found("Fuel record")
    record_event(
        db,
        action="fuel.deleted",
        entity_type="fuel_record",
        entity_id=record.id,
        actor=user,
        request=request,
        summary=f"Fuel record of {record.litres} l removed",
        changes={
            "filled_at": record.filled_at.isoformat(),
            "total_cost": str(record.total_cost),
            "odometer_km": str(record.odometer_km),
        },
    )
    db.delete(record)
    commit(db)
