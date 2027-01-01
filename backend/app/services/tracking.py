"""Vehicle positions: which fix is current, and what a truck is doing on the map."""

import hashlib
from datetime import datetime, timedelta

from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import distinct_on, insert
from sqlalchemy.orm import Session

from ..models import Dispatch, DispatchStatus, PositionSource, TruckStatus, VehiclePosition

STALE_AFTER = timedelta(minutes=30)
IDLE_SPEED_KMH = 2.0


def hash_key(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()


def confirm_transit(db: Session, truck_id: int, at: datetime) -> None:
    """A real position reported after departure shows the trip is under way."""
    db.execute(
        update(Dispatch)
        .where(
            Dispatch.truck_id == truck_id,
            Dispatch.status == DispatchStatus.IN_TRANSIT,
            Dispatch.in_transit_at.is_(None),
            Dispatch.dispatched_at < at,
        )
        .values(in_transit_at=at)
    )


def latest_positions(db: Session, truck_ids: list[int]) -> dict[int, VehiclePosition]:
    """Newest fix per truck. A real fix (GPS or manual) always wins over a simulated one."""
    if not truck_ids:
        return {}
    rows = db.scalars(
        select(VehiclePosition)
        .where(VehiclePosition.truck_id.in_(truck_ids))
        .ext(distinct_on(VehiclePosition.truck_id))
        .order_by(
            VehiclePosition.truck_id,
            (VehiclePosition.source == PositionSource.SIMULATED),
            VehiclePosition.recorded_at.desc(),
        )
    )
    return {p.truck_id: p for p in rows}


def map_status(status: TruckStatus, position: VehiclePosition | None, now: datetime) -> str:
    """ "Idle" = in transit but a recent fix shows the truck is not moving."""
    if (
        status == TruckStatus.IN_TRANSIT
        and position is not None
        and position.speed_kmh is not None
        and position.speed_kmh < IDLE_SPEED_KMH
        and now - position.recorded_at <= STALE_AFTER
    ):
        return "idle"
    return status.value


def add_fixes(db: Session, rows: list[dict]) -> int:
    """Insert fixes, ignoring ones already stored (devices retry). Returns the number added."""
    result = db.execute(
        insert(VehiclePosition)
        .values(rows)
        .on_conflict_do_nothing(constraint="uq_vehicle_positions_fix")
        .returning(VehiclePosition.id)
    )
    return len(result.all())
