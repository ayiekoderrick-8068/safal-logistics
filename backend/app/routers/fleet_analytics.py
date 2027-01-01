"""Fleet analytics dashboard and its export."""

from datetime import date, timedelta
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import Response
from sqlalchemy.orm import Session

from ..audit import record_event
from ..db import get_db
from ..deps import get_current_user
from ..models import Role, User
from ..services import fleet_analytics as service
from ..services.app_settings import is_sample_data
from ..services.exports import XLSX_MEDIA_TYPE, _col, write_csv, write_xlsx
from ..services.operations import invalid, local_today

router = APIRouter(prefix="/api/fleet-analytics", tags=["fleet analytics"])
Reader = Annotated[User, Depends(get_current_user)]
DB = Annotated[Session, Depends(get_db)]
MAX_DAYS = 366
COST_ROLES = (Role.ADMIN, Role.OPERATIONS, Role.FLEET_MANAGER, Role.COMPLIANCE)


def _range(start: date | None, end: date | None) -> tuple[date, date]:
    end = end or local_today()
    start = start or end - timedelta(days=29)
    if start > end or (end - start).days + 1 > MAX_DAYS:
        raise invalid(f"Choose 1 to {MAX_DAYS} days with the start on or before the end")
    return start, end


@router.get("")
def overview(
    db: DB,
    user: Reader,
    start: date | None = Query(None),
    end: date | None = Query(None),
    truck_id: int | None = None,
) -> dict[str, Any]:
    start, end = _range(start, end)
    length = timedelta(days=(end - start).days + 1)
    costs = user.role in COST_ROLES
    current = service.period(db, start, end, truck_id, costs)
    previous = service.period(db, start - length, end - length, truck_id, costs)
    return {
        "start": start,
        "end": end,
        "previous_start": start - length,
        "previous_end": end - length,
        "costs_visible": costs,
        "sample_data": is_sample_data(db),
        "now": service.snapshot(db, truck_id),
        **current,
        "previous": previous["totals"],
        "previous_causes": previous["causes"],
    }


@router.get("/export.{kind}")
def export(
    kind: str,
    request: Request,
    db: DB,
    user: Reader,
    start: date | None = Query(None),
    end: date | None = Query(None),
    truck_id: int | None = None,
) -> Response:
    if kind not in ("csv", "xlsx"):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Unknown export")
    if user.role not in COST_ROLES:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "You do not have permission to export")
    start, end = _range(start, end)
    rows = service.period(db, start, end, truck_id, True)["trucks"]
    columns = [
        _col("Truck", "truck"),
        _col("Deliveries", "deliveries"),
        _col("Late", "late"),
        _col("On time %", "on_time_pct"),
        _col("Utilisation %", "utilisation_pct"),
        _col("Distance km", "distance_km"),
        _col("Fuel cost KES", "fuel_cost"),
        _col("Maintenance cost KES", "maintenance_cost"),
        _col("Downtime minutes", "downtime_minutes"),
    ]
    preamble = [("LogiTrack report", "Fleet performance"), ("Period", f"{start} to {end}")]
    if is_sample_data(db):
        preamble.append(("Data source", "SAMPLE demonstration data - not live operations"))
    if kind == "csv":
        content = write_csv(columns, rows, preamble)[0].encode()
        media = "text/csv; charset=utf-8"
    else:
        content = write_xlsx(columns, rows, preamble, "Fleet performance")
        media = XLSX_MEDIA_TYPE
    record_event(
        db,
        action="report.exported",
        entity_type="report",
        entity_id=0,
        actor=user,
        request=request,
        summary=f"Fleet performance {kind} {start} to {end}",
    )
    db.commit()
    name = f"logitrack-fleet-{start:%Y%m%d}-{end:%Y%m%d}.{kind}"
    return Response(
        content,
        media_type=media,
        headers={"Content-Disposition": f'attachment; filename="{name}"'},
    )
