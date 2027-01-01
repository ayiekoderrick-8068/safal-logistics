from datetime import date, datetime
from decimal import Decimal

from pydantic import AwareDatetime, BaseModel, Field, model_validator

from .models_maintenance import BreakdownSeverity, FaultCategory
from .schemas_ops import Ref


class PlanIn(BaseModel):
    truck_id: int
    title: str = Field(min_length=3, max_length=120)
    interval_km: int | None = Field(default=None, ge=100, le=500_000)
    interval_days: int | None = Field(default=None, ge=1, le=3650)
    last_done_on: date
    last_done_km: Decimal | None = Field(default=None, ge=0, le=9_999_999)

    @model_validator(mode="after")
    def complete(self) -> PlanIn:
        if not (self.interval_km or self.interval_days):
            raise ValueError("Give a distance interval, a time interval, or both")
        if self.interval_km and self.last_done_km is None:
            raise ValueError("A distance interval needs the odometer at the last service")
        return self


class RecordIn(BaseModel):
    truck_id: int
    plan_id: int | None = None
    performed_on: date
    odometer_km: Decimal | None = Field(default=None, ge=0, le=9_999_999)
    description: str = Field(min_length=3, max_length=500)
    vendor: str | None = Field(default=None, max_length=120)
    cost: Decimal = Field(ge=0, le=100_000_000, decimal_places=2)


class FaultIn(BaseModel):
    truck_id: int
    severity: BreakdownSeverity
    category: FaultCategory
    description: str = Field(min_length=5, max_length=2000)
    started_at: AwareDatetime | None = None
    vehicle_down: bool = True


class ServiceRow(BaseModel):
    plan_id: int
    truck: Ref
    title: str
    interval_km: int | None
    interval_days: int | None
    state: str
    summary: str
    due_on: date | None
    due_km: float | None


class FaultRow(BaseModel):
    id: int
    number: str
    truck: Ref
    severity: str
    category: str
    description: str
    started_at: datetime
    restored_at: datetime | None
    vehicle_down: bool
    work_order: str | None
    work_order_status: str | None


class RecordRow(BaseModel):
    id: int
    truck: Ref
    performed_on: date
    odometer_km: float | None
    description: str
    vendor: str | None
    cost: float


class VehicleCare(BaseModel):
    truck: Ref
    faults: int
    downtime_minutes: int
    mtbf_hours: float | None
    mttr_minutes: float | None
    service_cost: float
    parts_cost: float


class CareOverview(BaseModel):
    days: int
    services: list[ServiceRow]
    faults: list[FaultRow]
    records: list[RecordRow]
    vehicles: list[VehicleCare]


class FuelIn(BaseModel):
    truck_id: int
    filled_at: AwareDatetime
    litres: Decimal = Field(gt=0, le=5000, decimal_places=2)
    total_cost: Decimal = Field(ge=0, le=10_000_000, decimal_places=2)
    odometer_km: Decimal = Field(ge=0, le=9_999_999, decimal_places=1)
    full_tank: bool = True
    station: str | None = Field(default=None, max_length=120)
    notes: str | None = Field(default=None, max_length=255)


class FuelRow(BaseModel):
    id: int
    truck: Ref
    driver_name: str | None
    filled_at: datetime
    litres: float
    total_cost: float
    odometer_km: float
    full_tank: bool
    station: str | None
    km_per_litre: float | None
    unusual: bool


class FuelVehicle(BaseModel):
    truck: Ref
    litres: float
    cost: float
    distance_km: float
    km_per_litre: float | None
    cost_per_km: float | None
    unusual: int


class FuelMonth(BaseModel):
    month: str
    litres: float
    cost: float


class FuelOverview(BaseModel):
    days: int
    litres: float
    cost: float
    km_per_litre: float | None
    cost_per_km: float | None
    vehicles: list[FuelVehicle]
    months: list[FuelMonth]
    records: list[FuelRow]
