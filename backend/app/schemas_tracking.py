from datetime import datetime
from typing import Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, field_validator

from .models import PositionSource, TruckStatus, VehicleCategory

MapStatus = Literal["available", "loading", "in_transit", "idle", "maintenance", "out_of_service"]


class Fix(BaseModel):
    """One reported location. Timestamps must carry a time zone."""

    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)
    recorded_at: AwareDatetime
    speed_kmh: float | None = Field(default=None, ge=0, le=250)
    heading: float | None = Field(default=None, ge=0, lt=360)


class ManualFix(BaseModel):
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)
    recorded_at: AwareDatetime | None = None
    note: str | None = Field(default=None, max_length=255)


class DeviceBatch(BaseModel):
    positions: list[Fix] = Field(min_length=1, max_length=500)


class IngestResult(BaseModel):
    accepted: int
    duplicates: int


class PositionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    latitude: float
    longitude: float
    recorded_at: datetime
    speed_kmh: float | None
    heading: float | None
    source: PositionSource
    note: str | None = None


class TripOut(BaseModel):
    load_ref: str
    origin: str
    destination: str
    dispatched_at: datetime
    expected_arrival_at: datetime
    is_delayed: bool


class MapVehicle(BaseModel):
    id: int
    registration: str
    make: str | None
    model: str | None
    category: VehicleCategory | None
    capacity_tonnes: float
    status: TruckStatus
    map_status: MapStatus
    driver_name: str | None
    position: PositionOut | None
    stale: bool
    trip: TripOut | None


class SiteIn(BaseModel):
    name: str = Field(min_length=2, max_length=80)
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)

    @field_validator("name", mode="before")
    @classmethod
    def normalise(cls, v: str) -> str:
        return " ".join(str(v).split()).title()  # matches how route endpoints are stored


class SiteOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    name: str
    latitude: float
    longitude: float


class CommandCentre(BaseModel):
    generated_at: datetime
    stale_after_minutes: int
    vehicles: list[MapVehicle]
    sites: list[SiteOut]
    sites_without_coordinates: list[str]
    counts: dict[str, int]
    sample_data: bool


class DeviceIn(BaseModel):
    truck_id: int
    name: str = Field(min_length=2, max_length=80)


class DeviceUpdate(BaseModel):
    is_active: bool


class DeviceOut(BaseModel):
    id: int
    name: str
    truck_id: int
    registration: str
    is_active: bool
    last_seen_at: datetime | None


class DeviceCreated(DeviceOut):
    key: str  # shown once; only its hash is stored
