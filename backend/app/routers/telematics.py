"""Position ingestion for GPS hardware and telematics providers.

No user session: each device authenticates with its own key in `X-Device-Key`, and can
only report the truck it is registered to.
"""

from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import PositionSource, TrackingDevice
from ..schemas_tracking import DeviceBatch, IngestResult
from ..services.operations import commit, not_in_future, utcnow
from ..services.tracking import add_fixes, confirm_transit, hash_key

router = APIRouter(prefix="/api/telematics", tags=["telematics"])


def device_from_key(
    x_device_key: Annotated[str | None, Header()] = None, db: Session = Depends(get_db)
) -> TrackingDevice:
    device = None
    if x_device_key:
        device = db.scalar(
            select(TrackingDevice).where(TrackingDevice.key_hash == hash_key(x_device_key))
        )
    if device is None or not device.is_active:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Unknown or disabled device key")
    return device


@router.post("/positions", response_model=IngestResult)
def ingest(
    body: DeviceBatch,
    device: Annotated[TrackingDevice, Depends(device_from_key)],
    db: Session = Depends(get_db),
) -> IngestResult:
    rows = [
        {
            **fix.model_dump(),
            "recorded_at": not_in_future(fix.recorded_at, "Position time"),
            "truck_id": device.truck_id,
            "source": PositionSource.GPS,
            "device_id": device.id,
        }
        for fix in body.positions
    ]
    added = add_fixes(db, rows)
    confirm_transit(db, device.truck_id, max(r["recorded_at"] for r in rows))
    device.last_seen_at = utcnow()
    commit(db)
    return IngestResult(accepted=added, duplicates=len(rows) - added)
