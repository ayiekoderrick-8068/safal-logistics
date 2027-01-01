from datetime import datetime

from pydantic import AwareDatetime, BaseModel, Field

from .models import DriverAvailability, DriverIncidentType, IncidentSeverity
from .schemas_ops import DriverIn, DriverOut, Ref


class DriverUpdate(DriverIn):
    is_active: bool = True


class AvailabilityIn(BaseModel):
    availability: DriverAvailability


class IncidentIn(BaseModel):
    type: DriverIncidentType
    severity: IncidentSeverity
    occurred_at: AwareDatetime
    description: str = Field(min_length=5, max_length=500)
    dispatch_id: int | None = None


class ResolveIn(BaseModel):
    resolution: str = Field(min_length=3, max_length=500)


class IncidentOut(BaseModel):
    id: int
    type: DriverIncidentType
    severity: IncidentSeverity
    occurred_at: datetime
    description: str
    trip: Ref | None
    resolved_at: datetime | None
    resolution: str | None


class Performance(BaseModel):
    trips: int
    on_time: int
    on_time_rate: float | None
    average_late_minutes: int | None
    distance_km: float
    incidents: int


class DriverPerformance(Performance):
    driver: Ref


class TripRow(BaseModel):
    id: int
    load_ref: str
    route: str
    truck: str
    dispatched_at: datetime
    actual_arrival_at: datetime | None
    status: str
    late_minutes: int
    is_late: bool


class DriverProfile(BaseModel):
    driver: DriverOut
    days: int
    performance: Performance
    trips: list[TripRow]
    incidents: list[IncidentOut]


class ActiveDelivery(BaseModel):
    id: int
    load_ref: str
    order_number: str | None
    customer: str | None
    truck: Ref
    driver: Ref | None
    route: str
    dispatched_at: datetime
    expected_arrival_at: datetime
    confirmed_in_transit: bool
    state: str  # late | due_soon | on_time
    late_minutes: int
    open_delays: int
    last_position_at: datetime | None


class RiskOrder(BaseModel):
    id: int
    number: str
    customer: str
    stage: str
    required_by: datetime
    reason: str


class Monitor(BaseModel):
    active: list[ActiveDelivery]
    at_risk: list[RiskOrder]
    delivered_today: int
    on_time_today: int
