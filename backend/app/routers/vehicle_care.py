"""Vehicle servicing and faults, seen from Logistics. Repairs themselves (work orders,
parts, restoration) stay in Maintenance Operations and are read from there."""

from collections import defaultdict
from datetime import timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload

from ..audit import record_event
from ..db import get_db
from ..deps import require_roles
from ..models import Role, Truck, User, VehicleServicePlan, VehicleServiceRecord
from ..models_maintenance import Breakdown, StockMovement, WorkOrder
from ..schemas_care import (
    CareOverview,
    FaultIn,
    FaultRow,
    PlanIn,
    RecordIn,
    RecordRow,
    ServiceRow,
    VehicleCare,
)
from ..schemas_maintenance import BreakdownIn
from ..schemas_ops import Ref
from ..services import maintenance_analytics
from ..services.operations import (
    commit,
    conflict,
    invalid,
    local_today,
    not_found,
    not_in_future,
    utcnow,
)
from ..services.vehicle_care import ensure_equipment, service_due
from .maintenance_work import open_breakdown

router = APIRouter(prefix="/api/vehicle-care", tags=["vehicle care"])
Personnel = Annotated[
    User, Depends(require_roles(Role.OPERATIONS, Role.FLEET_MANAGER, Role.COMPLIANCE))
]
FleetWriter = Annotated[User, Depends(require_roles(Role.FLEET_MANAGER))]
Reporter = Annotated[User, Depends(require_roles(Role.FLEET_MANAGER, Role.OPERATIONS))]
DB = Annotated[Session, Depends(get_db)]
STATE_ORDER = ("overdue", "due_soon", "unknown", "ok")


def _truck(db: Session, truck_id: int) -> Truck:
    truck = db.get(Truck, truck_id, with_for_update=True)
    if truck is None:
        raise not_found("Truck")
    return truck


def _ref(t: Truck) -> Ref:
    return Ref(id=t.id, label=t.registration)


def _audit(db, request, user, action: str, entity: str, ident: int, summary: str) -> None:
    record_event(
        db,
        action=action,
        entity_type=entity,
        entity_id=ident,
        actor=user,
        request=request,
        summary=summary,
    )


def _service_row(plan: VehicleServicePlan) -> ServiceRow:
    due = service_due(plan, local_today())
    return ServiceRow(
        plan_id=plan.id,
        truck=_ref(plan.truck),
        title=plan.title,
        interval_km=plan.interval_km,
        interval_days=plan.interval_days,
        state=due.state,
        summary=due.describe(),
        due_on=due.due_on,
        due_km=due.due_km,
    )


@router.get("/overview", response_model=CareOverview)
def overview(
    db: DB,
    _: Personnel,
    days: Annotated[int, Query(ge=7, le=365)] = 90,
    truck_id: int | None = None,
) -> CareOverview:
    query = select(Truck).order_by(Truck.registration)
    if truck_id is not None:
        query = query.where(Truck.id == truck_id)
    trucks = {t.id: t for t in db.scalars(query)}
    by_equipment = {t.equipment_id: t for t in trucks.values() if t.equipment_id}
    start = utcnow() - timedelta(days=days)

    plans = db.scalars(
        select(VehicleServicePlan)
        .options(joinedload(VehicleServicePlan.truck))
        .where(VehicleServicePlan.is_active, VehicleServicePlan.truck_id.in_(trucks))
    )
    services = sorted(
        (_service_row(p) for p in plans),
        key=lambda s: (STATE_ORDER.index(s.state), s.truck.label),
    )

    breakdowns = db.scalars(
        select(Breakdown)
        .where(
            Breakdown.equipment_id.in_(by_equipment),
            (Breakdown.restored_at.is_(None)) | (Breakdown.restored_at >= start),
        )
        .order_by(Breakdown.started_at.desc())
    ).all()
    orders = {
        w.breakdown_id: w
        for w in db.scalars(
            select(WorkOrder)
            .where(WorkOrder.breakdown_id.in_([b.id for b in breakdowns]))
            .order_by(WorkOrder.id)
        )
    }
    faults = [
        FaultRow(
            id=b.id,
            number=b.number,
            truck=_ref(by_equipment[b.equipment_id]),
            severity=b.severity.value,
            category=b.category.value,
            description=b.description,
            started_at=b.started_at,
            restored_at=b.restored_at,
            vehicle_down=b.equipment_down,
            work_order=orders[b.id].number if b.id in orders else None,
            work_order_status=orders[b.id].status.value if b.id in orders else None,
        )
        for b in breakdowns
    ]

    since_day = local_today() - timedelta(days=days)
    records = db.scalars(
        select(VehicleServiceRecord)
        .options(joinedload(VehicleServiceRecord.truck))
        .where(
            VehicleServiceRecord.truck_id.in_(trucks),
            VehicleServiceRecord.performed_on >= since_day,
        )
        .order_by(VehicleServiceRecord.performed_on.desc(), VehicleServiceRecord.id.desc())
    ).all()
    service_cost: dict[int, float] = defaultdict(float)
    for r in records:
        service_cost[r.truck_id] += float(r.cost)

    # Downtime, MTBF and MTTR use the same definitions as Maintenance Operations.
    window = maintenance_analytics.make_window(None, None, days)
    reliability = {
        row["equipment_id"]: row
        for row in maintenance_analytics.per_equipment(db, window)
        if row["equipment_id"] in by_equipment
    }
    parts: dict[int, float] = {
        equipment_id: float(cost or 0)
        for equipment_id, cost in db.execute(
            select(
                WorkOrder.equipment_id,
                func.sum(-StockMovement.quantity * StockMovement.unit_cost),
            )
            .join(StockMovement, StockMovement.work_order_id == WorkOrder.id)
            .where(WorkOrder.equipment_id.in_(by_equipment), StockMovement.occurred_at >= start)
            .group_by(WorkOrder.equipment_id)
        )
    }
    vehicles = []
    for t in trucks.values():
        row = reliability.get(t.equipment_id)
        vehicles.append(
            VehicleCare(
                truck=_ref(t),
                faults=row["breakdowns"] if row else 0,
                downtime_minutes=row["downtime_minutes"] if row else 0,
                mtbf_hours=row["mtbf_hours"] if row else None,
                mttr_minutes=row["mttr_minutes"] if row else None,
                service_cost=service_cost[t.id],
                parts_cost=parts.get(t.equipment_id, 0.0),
            )
        )
    return CareOverview(
        days=days,
        services=services,
        faults=faults,
        records=[
            RecordRow(
                id=r.id,
                truck=_ref(r.truck),
                performed_on=r.performed_on,
                odometer_km=float(r.odometer_km) if r.odometer_km is not None else None,
                description=r.description,
                vendor=r.vendor,
                cost=float(r.cost),
            )
            for r in records[:50]
        ],
        vehicles=vehicles,
    )


@router.post("/plans", response_model=ServiceRow, status_code=status.HTTP_201_CREATED)
def create_plan(body: PlanIn, request: Request, db: DB, user: FleetWriter) -> ServiceRow:
    truck = _truck(db, body.truck_id)
    if body.last_done_on > local_today():
        raise invalid("The last service cannot be in the future")
    plan = VehicleServicePlan(**body.model_dump(exclude={"truck_id"}), truck=truck)
    db.add(plan)
    db.flush()
    _audit(db, request, user, "service_plan.created", "service_plan", plan.id,
           f"{plan.title} for {truck.registration}")  # fmt: skip
    commit(db)
    return _service_row(plan)


@router.post("/plans/{plan_id}/stop", status_code=status.HTTP_204_NO_CONTENT)
def stop_plan(plan_id: int, request: Request, db: DB, user: FleetWriter) -> None:
    plan = db.get(VehicleServicePlan, plan_id, with_for_update=True)
    if plan is None:
        raise not_found("Service plan")
    if not plan.is_active:
        raise conflict("That plan is already stopped.")
    plan.is_active = False
    _audit(db, request, user, "service_plan.stopped", "service_plan", plan.id, plan.title)
    commit(db)


@router.post("/records", status_code=status.HTTP_204_NO_CONTENT)
def record_service(body: RecordIn, request: Request, db: DB, user: FleetWriter) -> None:
    truck = _truck(db, body.truck_id)
    if body.performed_on > local_today():
        raise invalid("The service date cannot be in the future")
    if body.plan_id is not None:
        plan = db.get(VehicleServicePlan, body.plan_id)
        if plan is None or plan.truck_id != truck.id:
            raise invalid("That service plan is not for this truck")
        if plan.interval_km and body.odometer_km is None:
            raise invalid("Enter the odometer reading: this plan is based on distance")
        if body.performed_on < plan.last_done_on:
            raise invalid(f"The plan was last done later, on {plan.last_done_on:%d %b %Y}")
        plan.last_done_on = body.performed_on
        if body.odometer_km is not None:
            plan.last_done_km = body.odometer_km
    if body.odometer_km is not None and body.odometer_km > (truck.odometer_km or 0):
        truck.odometer_km = body.odometer_km
    record = VehicleServiceRecord(**body.model_dump(), recorded_by_id=user.id)
    db.add(record)
    db.flush()
    _audit(db, request, user, "service.recorded", "service_record", record.id,
           f"Service recorded for {truck.registration}")  # fmt: skip
    commit(db)


@router.post("/faults", status_code=status.HTTP_201_CREATED)
def report_fault(body: FaultIn, request: Request, db: DB, user: Reporter) -> dict[str, str]:
    """Logs a breakdown and repair work order in Maintenance Operations."""
    truck = _truck(db, body.truck_id)
    equipment = ensure_equipment(db, truck)
    started = not_in_future(body.started_at or utcnow(), "Failure time")
    existing = db.scalar(
        select(Breakdown).where(
            Breakdown.equipment_id == equipment.id,
            (Breakdown.restored_at.is_(None)) | (Breakdown.restored_at > started),
        )
    )
    if existing:
        raise conflict(
            f"{truck.registration} already has {existing.number} covering that time; "
            "update it in Maintenance Operations."
        )
    details = BreakdownIn(
        equipment_id=equipment.id,
        started_at=started,
        severity=body.severity,
        category=body.category,
        description=body.description,
        equipment_down=body.vehicle_down,
    )
    breakdown = open_breakdown(db, equipment, details, started, user)
    _audit(db, request, user, "breakdown.logged", "breakdown", breakdown.id,
           f"{breakdown.number} on {truck.registration}")  # fmt: skip
    commit(db)
    return {"number": breakdown.number}
