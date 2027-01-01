"""Phase 1: dispatch driver gate, truck double-booking, privacy, positions and devices."""

from datetime import UTC, date, datetime, timedelta

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import (
    Driver,
    LoadingBay,
    LoadingSchedule,
    PositionSource,
    Role,
    Truck,
    TruckStatus,
    VehiclePosition,
)
from app.sample_data import clear_sample_data, load_sample_data
from app.services.compliance import driver_blockers
from app.services.simulation import simulate_positions
from app.services.tracking import latest_positions, map_status
from tests.conftest import TEST_PASSWORD

NOW = datetime.now(UTC).replace(microsecond=0)


def login(client, make_user, role: Role, name: str = "user") -> None:
    make_user(name, role=role)
    r = client.post("/api/auth/login", json={"username": name, "password": TEST_PASSWORD})
    assert r.status_code == 200, r.text


@pytest.fixture
def truck(db: Session) -> int:
    t = Truck(
        registration="KDA 001A",
        capacity_tonnes=10,
        driver=Driver(full_name="Ann", licence_number="L1", phone="+254700000000"),
    )
    db.add(t)
    db.commit()
    return t.id


def fix(at: datetime, lat: float = -1.29, **kw) -> dict:
    return {"latitude": lat, "longitude": 36.82, "recorded_at": at.isoformat(), **kw}


# ---------- driver gate ----------
def test_driver_blockers() -> None:
    today = date(2027, 1, 1)
    t = Truck(registration="KDA 001A", capacity_tonnes=10)
    assert "no driver" in driver_blockers(t, today)[0]
    t.driver = Driver(full_name="Ann", licence_number="L1", is_active=True)
    assert driver_blockers(t, today) == []  # no recorded expiry does not block
    t.driver.licence_expiry = today
    assert driver_blockers(t, today) == []  # valid through the expiry date
    t.driver.licence_expiry = today - timedelta(days=1)
    assert "expired" in driver_blockers(t, today)[0]
    t.driver.is_active = False
    assert "not an active driver" in driver_blockers(t, today)[0]


# ---------- double booking ----------
def test_database_rejects_overlapping_truck_bookings(db: Session, truck: int) -> None:
    bays = [LoadingBay(code=c, name=c) for c in ("A", "B")]
    db.add_all(bays)
    db.commit()

    def booking(bay: LoadingBay) -> LoadingSchedule:
        return LoadingSchedule(
            truck_id=truck,
            bay_id=bay.id,
            scheduled_start=NOW,
            scheduled_end=NOW + timedelta(hours=1),
        )

    db.add(booking(bays[0]))
    db.commit()
    db.add(booking(bays[1]))  # bypasses the application check
    with pytest.raises(IntegrityError, match="ex_loading_schedules_truck_overlap"):
        db.commit()
    db.rollback()


# ---------- privacy ----------
@pytest.mark.parametrize(("role", "visible"), [(Role.VIEWER, False), (Role.OPERATIONS, True)])
def test_driver_personal_data_by_role(client, make_user, truck, role, visible) -> None:
    login(client, make_user, role)
    [d] = client.get("/api/drivers").json()
    assert d["full_name"] == "Ann"
    assert (d["phone"] is not None) is visible
    assert (d["licence_number"] is not None) is visible


def test_position_history_is_not_for_viewers(client, make_user, truck) -> None:
    login(client, make_user, Role.VIEWER)
    assert client.get("/api/command-centre").status_code == 200
    assert client.get(f"/api/trucks/{truck}/positions").status_code == 403
    assert client.post(f"/api/trucks/{truck}/positions", json=fix(NOW)).status_code == 403
    assert client.get("/api/tracking-devices").status_code == 403


# ---------- vehicle profile ----------
def test_vehicle_profile_fields(auth_client) -> None:
    c = auth_client
    r = c.post(
        "/api/trucks",
        json={"registration": "KDB 2B", "capacity_tonnes": 8, "year": 2020, "fuel_type": "diesel"},
    )
    assert r.status_code == 201, r.text
    url = f"/api/trucks/{r.json()['id']}"
    r = c.patch(url, json={"odometer_km": 1200.5, "condition": "good", "year": None})
    assert r.json()["odometer_km"] == 1200.5 and r.json()["year"] is None
    assert r.json()["fuel_type"] == "diesel"  # omitted fields are untouched
    assert c.patch(url, json={"odometer_km": -1}).status_code == 422


# ---------- devices and positions ----------
def test_device_reports_only_its_truck_and_retries_are_ignored(auth_client, truck) -> None:
    c = auth_client
    device = c.post("/api/tracking-devices", json={"truck_id": truck, "name": "Unit 1"}).json()
    key = {"X-Device-Key": device["key"]}
    assert "key" not in c.get("/api/tracking-devices").json()[0]
    batch = {"positions": [fix(NOW - timedelta(minutes=2), speed_kmh=40, heading=90)]}

    c.cookies.clear()  # devices have no user session
    url = "/api/telematics/positions"
    assert c.post(url, json=batch).status_code == 401
    assert c.post(url, json=batch, headers={"X-Device-Key": "wrong"}).status_code == 401
    assert c.post(url, json=batch, headers=key).json() == {"accepted": 1, "duplicates": 0}
    assert c.post(url, json=batch, headers=key).json() == {"accepted": 0, "duplicates": 1}
    future = {"positions": [fix(NOW + timedelta(hours=1))]}
    assert c.post(url, json=future, headers=key).status_code == 422
    naive = {"positions": [{**batch["positions"][0], "recorded_at": "2026-01-01T00:00:00"}]}
    assert c.post(url, json=naive, headers=key).status_code == 422


def test_disabled_device_is_refused(auth_client, truck) -> None:
    c = auth_client
    device = c.post("/api/tracking-devices", json={"truck_id": truck, "name": "Unit 1"}).json()
    c.patch(f"/api/tracking-devices/{device['id']}", json={"is_active": False})
    r = c.post(
        "/api/telematics/positions",
        json={"positions": [fix(NOW)]},
        headers={"X-Device-Key": device["key"]},
    )
    assert r.status_code == 401


def test_real_positions_win_over_simulated(db: Session, truck: int) -> None:
    for source, minutes, lat in (("manual", 60, 1.0), ("simulated", 0, 2.0)):
        db.add(
            VehiclePosition(
                truck_id=truck,
                recorded_at=NOW - timedelta(minutes=minutes),
                latitude=lat,
                longitude=36,
                source=PositionSource(source),
            )
        )
    db.commit()
    assert latest_positions(db, [truck])[truck].source == PositionSource.MANUAL


def test_idle_needs_a_recent_stationary_fix() -> None:
    p = VehiclePosition(recorded_at=NOW, speed_kmh=0.0)
    assert map_status(TruckStatus.IN_TRANSIT, p, NOW) == "idle"
    assert map_status(TruckStatus.IN_TRANSIT, p, NOW + timedelta(hours=1)) == "in_transit"
    assert map_status(TruckStatus.AVAILABLE, p, NOW) == "available"
    assert map_status(TruckStatus.IN_TRANSIT, None, NOW) == "in_transit"


def test_command_centre_and_manual_position(auth_client, truck) -> None:
    c = auth_client
    [v] = c.get("/api/command-centre").json()["vehicles"]
    assert v["position"] is None and v["driver_name"] == "Ann"
    url = f"/api/trucks/{truck}/positions"
    assert c.post(url, json={"latitude": 91, "longitude": 0}).status_code == 422
    assert c.post(url, json={"latitude": -1.29, "longitude": 36.82}).status_code == 201
    [v] = c.get("/api/command-centre").json()["vehicles"]
    assert v["position"]["source"] == "manual" and v["stale"] is False
    assert len(c.get(url).json()) == 1


def test_sites_are_saved_by_name_and_missing_ones_listed(auth_client) -> None:
    c = auth_client
    c.post(
        "/api/routes",
        json={
            "origin": "nairobi",
            "destination": "nakuru",
            "distance_km": 160,
            "expected_duration_minutes": 180,
        },
    )
    assert c.get("/api/command-centre").json()["sites_without_coordinates"] == [
        "Nairobi",
        "Nakuru",
    ]
    first = c.put("/api/sites", json={"name": "nairobi", "latitude": -1, "longitude": 36}).json()
    again = c.put("/api/sites", json={"name": "Nairobi", "latitude": -2, "longitude": 36}).json()
    assert again["id"] == first["id"] and again["latitude"] == -2


def test_simulation_refuses_real_data(db: Session) -> None:
    with pytest.raises(RuntimeError, match="not sample data"):
        simulate_positions(db)


def test_sample_data_has_labelled_simulated_positions(db: Session) -> None:
    load_sample_data(db)
    sources = set(db.scalars(select(VehiclePosition.source)))
    assert sources == {PositionSource.SIMULATED}
    assert len(latest_positions(db, list(db.scalars(select(Truck.id))))) == 12
    clear_sample_data(db)
    assert db.scalar(select(VehiclePosition.id)) is None
