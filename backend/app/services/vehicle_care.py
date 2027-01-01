"""Rules for vehicle servicing, faults and fuel. All of it is arithmetic on recorded
readings; nothing here predicts failures."""

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from statistics import median

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import FuelRecord, Truck, VehicleServicePlan
from ..models_maintenance import Breakdown, Equipment, EquipmentCategory
from .operations import conflict

DUE_SOON_DAYS = 14
DUE_SOON_KM = 500
UNUSUAL_BELOW = 0.75  # of the truck's own median km/l
MIN_HISTORY = 3
FUEL_ALERT_WINDOW = timedelta(days=14)


@dataclass
class Due:
    state: str  # overdue | due_soon | ok | unknown
    due_on: date | None
    due_km: float | None
    days_left: int | None
    km_left: float | None

    def describe(self) -> str:
        parts = []
        if self.km_left is not None:
            parts.append(
                f"{abs(self.km_left):,.0f} km " + ("over" if self.km_left < 0 else "to go")
            )
        if self.days_left is not None:
            parts.append(
                f"{abs(self.days_left)} day(s) " + ("over" if self.days_left < 0 else "to go")
            )
        return ", ".join(parts) or "odometer not recorded"


def service_due(plan: VehicleServicePlan, today: date) -> Due:
    """Whichever of distance and time comes first."""
    due_on = days_left = due_km = km_left = None
    if plan.interval_days:
        due_on = plan.last_done_on + timedelta(days=plan.interval_days)
        days_left = (due_on - today).days
    if plan.interval_km:
        due_km = float(plan.last_done_km) + plan.interval_km
        if plan.truck.odometer_km is not None:
            km_left = due_km - float(plan.truck.odometer_km)
    if (days_left is not None and days_left < 0) or (km_left is not None and km_left < 0):
        state = "overdue"
    elif (days_left is not None and days_left <= DUE_SOON_DAYS) or (
        km_left is not None and km_left <= max(DUE_SOON_KM, plan.interval_km * 0.1)
    ):
        state = "due_soon"
    else:
        state = "unknown" if days_left is None and km_left is None else "ok"
    return Due(state, due_on, due_km, days_left, km_left)


def ensure_equipment(db: Session, truck: Truck) -> Equipment:
    """The truck's record in the maintenance register, created the first time it is needed."""
    if truck.equipment is None:
        code = "VEH-" + "".join(truck.registration.split())[:26]
        equipment = db.scalar(select(Equipment).where(Equipment.code == code))
        if equipment is None:
            equipment = Equipment(
                code=code,
                name=f"Truck {truck.registration}",
                category=EquipmentCategory.VEHICLE,
                manufacturer=truck.make,
                model=truck.model,
                facility="Fleet",
            )
            db.add(equipment)
        truck.equipment = equipment
        db.flush()
    if truck.equipment.archived_at is not None:
        raise conflict(
            f"{truck.registration} is archived in the maintenance register; restore it there first."
        )
    return truck.equipment


def open_faults(db: Session) -> list[tuple[Truck, Breakdown]]:
    return [
        (truck, bd)
        for truck, bd in db.execute(
            select(Truck, Breakdown)
            .join(Breakdown, Breakdown.equipment_id == Truck.equipment_id)
            .where(Breakdown.restored_at.is_(None))
            .order_by(Breakdown.started_at)
        )
    ]


@dataclass
class Interval:
    record: FuelRecord
    distance_km: float
    litres: float
    cost: float
    km_per_litre: float
    usual: float | None
    unusual: bool


def intervals(records: list[FuelRecord]) -> list[Interval]:
    """Full-tank to full-tank: fuel added since the previous full fill covers that distance.
    `records` must be one truck's, oldest first."""
    out: list[Interval] = []
    start = None
    litres = cost = 0.0
    for r in records:
        if start is None:
            start = r if r.full_tank else None
            continue
        litres += float(r.litres)
        cost += float(r.total_cost)
        if not r.full_tank:
            continue
        distance = float(r.odometer_km - start.odometer_km)
        if distance > 0:
            kmpl = round(distance / litres, 2)
            history = [i.km_per_litre for i in out]
            usual = round(median(history), 2) if len(history) >= MIN_HISTORY else None
            unusual = usual is not None and kmpl < usual * UNUSUAL_BELOW
            out.append(Interval(r, distance, litres, cost, kmpl, usual, unusual))
        start, litres, cost = r, 0.0, 0.0
    return out


def intervals_for(db: Session, truck_id: int) -> list[Interval]:
    return intervals(
        list(
            db.scalars(
                select(FuelRecord)
                .where(FuelRecord.truck_id == truck_id)
                .order_by(FuelRecord.filled_at)
            )
        )
    )


def fuel_truck_ids(db: Session, since: datetime | None = None) -> list[int]:
    query = select(FuelRecord.truck_id).distinct()
    if since:
        query = query.where(FuelRecord.filled_at >= since)
    return list(db.scalars(query))
