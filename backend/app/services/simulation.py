"""SIMULATED positions for demonstrations. Every row is stored with source "simulated".

Trucks move in a straight line between site coordinates: this is not road routing and not
a real location. Only runs on a database that is marked as sample data.
"""

import math
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, select
from sqlalchemy.orm import Session, joinedload

from ..models import (
    Dispatch,
    DispatchStatus,
    PositionSource,
    Site,
    Truck,
    VehiclePosition,
)
from .app_settings import is_sample_data
from .tracking import add_fixes

SITES = {
    "Nairobi": (-1.2921, 36.8219),
    "Eldoret": (0.5143, 35.2698),
    "Mombasa": (-4.0435, 39.6682),
    "Thika": (-1.0333, 37.0693),
    "Naivasha": (-0.7172, 36.4310),
    "Kisumu": (-0.0917, 34.7680),
    "Nakuru": (-0.3031, 36.0800),
}
DEPOT = "Nairobi"
STEP = timedelta(minutes=10)


def ensure_sites(db: Session) -> None:
    have = set(db.scalars(select(Site.name)))
    db.add_all(
        Site(name=name, latitude=lat, longitude=lng)
        for name, (lat, lng) in SITES.items()
        if name not in have
    )
    db.flush()


def _bearing(a: tuple[float, float], b: tuple[float, float]) -> float:
    lat1, lat2, dlng = math.radians(a[0]), math.radians(b[0]), math.radians(b[1] - a[1])
    y = math.sin(dlng) * math.cos(lat2)
    x = math.cos(lat1) * math.sin(lat2) - math.sin(lat1) * math.cos(lat2) * math.cos(dlng)
    return math.degrees(math.atan2(y, x)) % 360


def simulate_positions(db: Session, now: datetime | None = None) -> int:
    """Replace all simulated fixes with ones matching the current dispatches."""
    if not is_sample_data(db):
        raise RuntimeError("Refusing to simulate positions: the database is not sample data.")
    now = (now or datetime.now(UTC)).replace(second=0, microsecond=0)
    ensure_sites(db)
    sites = {s.name: (s.latitude, s.longitude) for s in db.scalars(select(Site))}
    db.execute(delete(VehiclePosition).where(VehiclePosition.source == PositionSource.SIMULATED))

    trips = {
        d.truck_id: d
        for d in db.scalars(
            select(Dispatch)
            .options(joinedload(Dispatch.route))
            .where(Dispatch.status == DispatchStatus.IN_TRANSIT)
            .order_by(Dispatch.dispatched_at)
        )
    }
    rows: list[dict] = []
    for index, truck_id in enumerate(db.scalars(select(Truck.id).order_by(Truck.id))):
        trip = trips.get(truck_id)
        start = sites.get(trip.route.origin) if trip else None
        end = sites.get(trip.route.destination) if trip else None
        if trip is None or start is None or end is None:
            depot = sites[DEPOT]
            # Spread parked trucks a few hundred metres apart so markers do not stack.
            rows.append(
                _row(
                    truck_id,
                    now,
                    depot[0] + 0.004 * (index % 4),
                    depot[1] + 0.004 * (index // 4),
                    0.0,
                    None,
                )
            )
            continue
        duration = (trip.expected_arrival_at - trip.dispatched_at).total_seconds()
        km = float(trip.route.distance_km)
        at = max(trip.dispatched_at, now - timedelta(hours=12))
        times = []
        while at < now:
            times.append(at)
            at += STEP
        times.append(now)
        for at in times:
            # An overdue truck is held short of its destination, stopped.
            share = min((at - trip.dispatched_at).total_seconds() / duration, 0.95)
            moving = share < 0.95
            rows.append(
                _row(
                    truck_id,
                    at,
                    start[0] + (end[0] - start[0]) * share,
                    start[1] + (end[1] - start[1]) * share,
                    round(km / (duration / 3600), 1) if moving else 0.0,
                    round(_bearing(start, end), 1),
                )
            )
    added = add_fixes(db, rows) if rows else 0
    db.commit()
    return added


def _row(truck_id, at, lat, lng, speed, heading) -> dict:
    return {
        "truck_id": truck_id,
        "recorded_at": at,
        "latitude": lat,
        "longitude": lng,
        "speed_kmh": min(speed, 250.0),
        "heading": heading,
        "source": PositionSource.SIMULATED,
    }
