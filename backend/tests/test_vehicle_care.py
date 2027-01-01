"""Phase 4: service schedules, faults through the maintenance register, and fuel."""

from datetime import UTC, date, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import FuelRecord, Role, Truck
from app.sample_data import clear_sample_data, load_sample_data
from app.services.alerts import refresh_alerts
from tests.conftest import TEST_PASSWORD
from tests.test_orders import new_order
from tests.test_workflow import setup  # noqa: F401

NOW = datetime.now(UTC).replace(microsecond=0)
TODAY = date.today()


def care(c, **params) -> dict:
    return c.get("/api/vehicle-care/overview", params=params).json()


def test_service_due_by_distance_then_recorded(auth_client, setup, db: Session) -> None:  # noqa: F811
    c, truck = auth_client, setup["truck"]
    c.patch(f"/api/trucks/{truck}", json={"odometer_km": 21000})
    plan = c.post(
        "/api/vehicle-care/plans",
        json={
            "truck_id": truck,
            "title": "Oil change",
            "interval_km": 10000,
            "last_done_on": str(TODAY - timedelta(days=30)),
            "last_done_km": 10000,
        },
    ).json()
    assert plan["state"] == "overdue" and "1,000 km over" in plan["summary"]
    refresh_alerts(db, force=True)
    assert "service_overdue" in {a["alert_type"] for a in c.get("/api/alerts").json()["items"]}
    body = {
        "truck_id": truck,
        "plan_id": plan["plan_id"],
        "performed_on": str(TODAY),
        "description": "Oil and filters",
        "cost": 15000,
    }
    assert c.post("/api/vehicle-care/records", json=body).status_code == 422  # no odometer
    assert c.post("/api/vehicle-care/records", json={**body, "odometer_km": 21000}).is_success
    data = care(c)
    assert data["services"][0]["state"] == "ok"
    assert data["vehicles"][0]["service_cost"] == 15000


def test_fault_reaches_maintenance_and_blocks_the_truck(auth_client, setup, db: Session) -> None:  # noqa: F811
    c, truck = auth_client, setup["truck"]
    body = {
        "truck_id": truck,
        "severity": "major",
        "category": "mechanical",
        "description": "Gearbox will not engage",
    }
    assert c.post("/api/vehicle-care/faults", json=body).status_code == 201
    assert c.post("/api/vehicle-care/faults", json=body).status_code == 409
    [fault] = care(c)["faults"]
    assert fault["work_order"] and fault["vehicle_down"]
    assert db.get(Truck, truck).equipment.category.value == "vehicle"

    oid = new_order(c, setup["route"]).json()["id"]
    r = c.post(
        f"/api/orders/{oid}/assign",
        json={
            "truck_id": truck,
            "bay_id": setup["bay"],
            "start": NOW.isoformat(),
            "end": (NOW + timedelta(hours=1)).isoformat(),
        },
    )
    assert r.status_code == 409 and "in maintenance" in r.json()["detail"]
    [vehicle] = c.get("/api/command-centre").json()["vehicles"]
    assert vehicle["map_status"] == "maintenance"


def fill(c, truck: int, days_ago: int, odometer: float, litres: float = 100, **kw):
    return c.post(
        "/api/fuel",
        json={
            "truck_id": truck,
            "filled_at": (NOW - timedelta(days=days_ago)).isoformat(),
            "litres": litres,
            "total_cost": litres * 180,
            "odometer_km": odometer,
            **kw,
        },
    )


def test_fuel_consumption_and_unusual_use(auth_client, setup, db: Session) -> None:  # noqa: F811
    c, truck = auth_client, setup["truck"]
    for n, days_ago in enumerate((20, 16, 12, 8)):
        assert fill(c, truck, days_ago, 1000 + n * 300).status_code == 201
    assert fill(c, truck, 6, 2000, 40, full_tank=False).status_code == 201
    assert fill(c, truck, 4, 2200, 160).status_code == 201  # 300 km on 200 l
    data = c.get("/api/fuel").json()
    assert data["vehicles"][0]["unusual"] == 1
    latest = data["records"][0]
    assert latest["km_per_litre"] == 1.5 and latest["unusual"]
    assert data["records"][1]["km_per_litre"] is None  # partial fill
    assert fill(c, truck, 2, 100).status_code == 422  # odometer went backwards
    assert fill(c, truck, 4, 2200).status_code == 409
    refresh_alerts(db, force=True)
    assert "fuel_anomaly" in {a["alert_type"] for a in c.get("/api/alerts").json()["items"]}
    assert c.delete(f"/api/fuel/{latest['id']}").status_code == 204


def test_viewers_have_no_access(auth_client, setup, make_user) -> None:  # noqa: F811
    make_user("viewer", role=Role.VIEWER)
    c = auth_client
    c.post("/api/auth/login", json={"username": "viewer", "password": TEST_PASSWORD})
    assert c.get("/api/vehicle-care/overview").status_code == 403
    assert c.get("/api/fuel").status_code == 403
    assert fill(c, setup["truck"], 1, 5).status_code == 403


def test_sample_care_data_loads_and_clears(db: Session) -> None:
    load_sample_data(db)
    assert db.scalar(select(FuelRecord.id))
    clear_sample_data(db)
    assert db.scalar(select(FuelRecord.id)) is None
