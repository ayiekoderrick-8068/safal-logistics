"""Phase 3: driver profiles, availability, incidents, performance and delivery monitoring."""

from datetime import UTC, datetime, timedelta

from sqlalchemy import select

from app.models import AuditEvent, Role
from tests.conftest import TEST_PASSWORD
from tests.test_orders import new_order
from tests.test_workflow import event, setup  # noqa: F401

NOW = datetime.now(UTC).replace(microsecond=0)


def driver_id(c) -> int:
    return c.get("/api/drivers").json()[0]["id"]


def driver_name(c, ident: int) -> str:
    return c.get(f"/api/drivers/{ident}").json()["driver"]["full_name"]


def dispatch(c, setup, ago: int = 10, required_by: timedelta | None = None) -> int:  # noqa: F811
    extra = {"required_by": (NOW + required_by).isoformat()} if required_by else {}
    oid = new_order(c, setup["route"], **extra).json()["id"]
    start = NOW - timedelta(minutes=ago + 30)
    sid = c.post(
        f"/api/orders/{oid}/assign",
        json={
            "truck_id": setup["truck"],
            "bay_id": setup["bay"],
            "start": start.isoformat(),
            "end": (NOW + timedelta(minutes=30)).isoformat(),
        },
    ).json()["schedule_id"]
    for name, mins in (("arrived", 25), ("loading_started", 20), ("loading_finished", 5)):
        event(c, sid, name, NOW - timedelta(minutes=ago + mins))
    r = c.post(
        "/api/dispatches",
        json={
            "schedule_id": sid,
            "route_id": setup["route"],
            "dispatched_at": (NOW - timedelta(minutes=ago)).isoformat(),
        },
    )
    assert r.status_code == 201, r.text
    return r.json()["id"]


def test_trip_stays_with_the_driver_who_drove_it(auth_client, setup) -> None:  # noqa: F811
    c = auth_client
    first = driver_id(c)
    name = driver_name(c, first)
    did = dispatch(c, setup)
    assert c.get(f"/api/drivers/{first}").json()["driver"]["on_trip"]
    c.post(f"/api/dispatches/{did}/deliver", json={})
    other = c.post(
        "/api/drivers", json={"full_name": "New Driver", "licence_number": "DL-NEW"}
    ).json()["id"]
    assert c.patch(f"/api/trucks/{setup['truck']}", json={"driver_id": other}).status_code == 200
    assert c.get(f"/api/dispatches/{did}/trip").json()["driver_name"] == name
    perf = c.get(f"/api/drivers/{first}").json()["performance"]
    assert perf["trips"] == 1 and perf["on_time_rate"] == 100
    rows = c.get("/api/drivers/performance").json()
    assert {r["driver"]["id"]: r["on_time_rate"] for r in rows}[other] is None


def test_unavailable_driver_blocks_assignment(auth_client, setup) -> None:  # noqa: F811
    c = auth_client
    did = driver_id(c)
    url = f"/api/drivers/{did}/availability"
    assert c.post(url, json={"availability": "on_leave"}).json()["availability"] == "on_leave"
    oid = new_order(c, setup["route"]).json()["id"]
    r = c.post(
        f"/api/orders/{oid}/assign",
        json={
            "truck_id": setup["truck"],
            "bay_id": setup["bay"],
            "start": NOW.isoformat(),
            "end": (NOW + timedelta(hours=1)).isoformat(),
        },
    )
    assert r.status_code == 409 and "on leave" in r.json()["detail"]


def test_edit_and_deactivate_driver(auth_client, setup, db) -> None:  # noqa: F811
    c = auth_client
    did = driver_id(c)
    body = {
        "full_name": "Jane Doe",
        "licence_number": "DL-900",
        "licence_class": "CE",
        "email": "jane@example.com",
    }
    assert c.patch(f"/api/drivers/{did}", json=body).json()["licence_class"] == "CE"
    assert c.patch(f"/api/drivers/{did}", json={**body, "email": "nope"}).status_code == 422
    trip = dispatch(c, setup)
    assert c.patch(f"/api/drivers/{did}", json={**body, "is_active": False}).status_code == 409
    c.post(f"/api/dispatches/{trip}/deliver", json={})
    r = c.patch(f"/api/drivers/{did}", json={**body, "is_active": False})
    assert r.status_code == 200 and r.json()["truck_id"] is None
    for e in db.scalars(select(AuditEvent).where(AuditEvent.action == "driver.updated")):
        assert "jane@example.com" not in str(e.changes)


def test_incidents(auth_client, setup) -> None:  # noqa: F811
    c = auth_client
    did = driver_id(c)
    body = {
        "type": "complaint",
        "severity": "low",
        "occurred_at": NOW.isoformat(),
        "description": "Customer complaint",
    }
    assert (
        c.post(f"/api/drivers/{did}/incidents", json={**body, "dispatch_id": 99}).status_code == 422
    )
    incident = c.post(f"/api/drivers/{did}/incidents", json=body).json()
    url = f"/api/driver-incidents/{incident['id']}/resolve"
    assert c.post(url, json={"resolution": "Discussed"}).json()["resolved_at"]
    assert c.post(url, json={"resolution": "Again"}).status_code == 409
    assert c.get(f"/api/drivers/{did}").json()["performance"]["incidents"] == 1


def test_monitor_flags_late_trips_and_orders_at_risk(auth_client, setup) -> None:  # noqa: F811
    c = auth_client
    dispatch(c, setup, ago=600, required_by=timedelta(hours=1))
    new_order(c, setup["route"], required_by=(NOW + timedelta(hours=20)).isoformat())
    data = c.get("/api/deliveries/monitor").json()
    [trip] = data["active"]
    assert trip["state"] == "late" and trip["driver"]["label"] == driver_name(c, driver_id(c))
    reasons = " ".join(o["reason"] for o in data["at_risk"])
    assert "deadline close" in reasons and "not yet assigned" in reasons


def test_viewers_cannot_see_driver_personal_data(auth_client, setup, make_user) -> None:  # noqa: F811
    c = auth_client
    did = driver_id(c)
    make_user("viewer", role=Role.VIEWER)
    c.post("/api/auth/login", json={"username": "viewer", "password": TEST_PASSWORD})
    assert c.get(f"/api/drivers/{did}").status_code == 403
    assert c.get("/api/drivers/performance").status_code == 403
    [d] = c.get("/api/drivers").json()
    assert d["licence_number"] is None and d["email"] is None
    assert c.get("/api/deliveries/monitor").status_code == 200
