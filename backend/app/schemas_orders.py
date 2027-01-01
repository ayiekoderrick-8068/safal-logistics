from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import AwareDatetime, BaseModel, Field, field_validator, model_validator

from .models import OrderPriority
from .schemas_ops import MAX_BOOKING, Ref

Stage = Literal[
    "pending", "assigned", "loading", "dispatched", "in_transit", "delivered", "cancelled"
]


class OrderIn(BaseModel):
    customer: str = Field(min_length=2, max_length=120)
    route_id: int
    weight_tonnes: Decimal = Field(gt=0, le=100, decimal_places=2)
    priority: OrderPriority = OrderPriority.NORMAL
    required_by: AwareDatetime | None = None
    notes: str | None = Field(default=None, max_length=500)

    @field_validator("customer", mode="before")
    @classmethod
    def strip(cls, v: str) -> str:
        return " ".join(str(v).split())


class CancelIn(BaseModel):
    reason: str = Field(min_length=3, max_length=255)


class Window(BaseModel):
    start: AwareDatetime
    end: AwareDatetime

    @model_validator(mode="after")
    def valid(self) -> Window:
        if self.end <= self.start:
            raise ValueError("Scheduled end must be after the start")
        if self.end - self.start > MAX_BOOKING:
            raise ValueError("A bay booking cannot exceed 12 hours")
        return self


class AssignIn(Window):
    truck_id: int
    bay_id: int


class Candidate(BaseModel):
    truck: Ref
    capacity_tonnes: float
    driver_name: str | None
    eligible: bool
    reasons: list[str]
    suggested: bool = False


class OrderOut(BaseModel):
    id: int
    number: str
    customer: str
    route: Ref
    weight_tonnes: float
    priority: OrderPriority
    required_by: datetime | None
    notes: str | None
    stage: Stage
    overdue: bool
    truck: Ref | None
    driver_name: str | None
    bay_name: str | None
    schedule_id: int | None
    schedule_status: str | None
    dispatch_id: int | None
    load_ref: str | None
    cancel_reason: str | None


class Board(BaseModel):
    orders: list[OrderOut]
    unlinked_loads: int
    delivered_window_hours: int


class TimelineEntry(BaseModel):
    at: datetime
    kind: str
    label: str
    detail: str | None = None


class NoteIn(BaseModel):
    body: str = Field(min_length=2, max_length=500)


class TripDetail(BaseModel):
    id: int
    load_ref: str
    stage: Stage
    truck: Ref
    driver_name: str | None
    route: Ref
    order: Ref | None
    customer: str | None
    dispatched_at: datetime
    expected_arrival_at: datetime
    actual_arrival_at: datetime | None
    late_minutes: int
    is_late: bool
    planned_distance_km: float
    travelled_distance_km: float | None
    received_by: str | None
    delivery_note: str | None
    notes: str | None
    timeline: list[TimelineEntry]
