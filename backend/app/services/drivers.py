"""Driver availability, trip attribution and performance figures."""

from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..models import Dispatch, DispatchStatus

PRIVATE_FIELDS = (
    "phone",
    "email",
    "licence_number",
    "licence_expiry",
    "licence_class",
    "emergency_contact_name",
    "emergency_contact_phone",
)


def on_trip_driver_ids(db: Session) -> set[int]:
    return set(
        db.scalars(
            select(Dispatch.driver_id).where(
                Dispatch.status == DispatchStatus.IN_TRANSIT, Dispatch.driver_id.is_not(None)
            )
        )
    )


def late_minutes(d: Dispatch, now: datetime) -> int:
    end = d.actual_arrival_at or now
    return max(0, int((end - d.expected_arrival_at).total_seconds() // 60))


def is_late(d: Dispatch, now: datetime) -> bool:
    return late_minutes(d, now) > get_settings().delay_grace_minutes


def summarise(dispatches: list[Dispatch], now: datetime) -> dict:
    """Delivered trips only. Rates are None, not zero, when there is nothing to measure."""
    done = [d for d in dispatches if d.status == DispatchStatus.DELIVERED]
    late = [d for d in done if is_late(d, now)]
    distance = sum(
        float(
            d.odometer_end_km - d.odometer_start_km
            if d.odometer_end_km is not None and d.odometer_start_km is not None
            else d.route.distance_km
        )
        for d in done
    )
    return {
        "trips": len(done),
        "on_time": len(done) - len(late),
        "on_time_rate": round(100 * (len(done) - len(late)) / len(done), 1) if done else None,
        "average_late_minutes": (
            round(sum(late_minutes(d, now) for d in late) / len(late)) if late else None
        ),
        "distance_km": round(distance, 1),
    }


def since(now: datetime, days: int) -> datetime:
    return now - timedelta(days=days)
