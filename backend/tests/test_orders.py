"""Phase 2: delivery orders, truck matching, board stages and trips."""

from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import AuditEvent, DeliveryOrder, Role
from app.sample_data import clear_sample_data, load_sample_data
from tests.conftest import TEST_PASSWORD
from tests.test_workflow import add_valid_documents, event, setup  # noqa: F401

NOW = datetime.now(UTC).replace(microsecond=0)
WINDOW = {"start": NOW - timedelta(minutes=30), "end": NOW + timedelta(hours=2)}
ISO = {k: v.isoformat() for k, v in WINDOW.items()}


def new_order(c, route: int, weight: float = 8, **kw):
    body = {"customer": "Acme  Ltd", "route_id": route, "weight_tonnes": weight, **kw}
    return c.post("/api/orders", json=body)


def stage(c, order_id: int) -> str:
    [o] = [o for o in c.get("/api/orders/board").json()["orders"] if o["id"] == order_id]
    return o["stage"]


def add_truck(c, registration: str, capacity: float, licence: str | None = None) -> int:
    body = {"registration": registration, "capacity_tonnes": capacity}
    if licence:
        d = c.post("/api/drivers", json={"full_name": licence, "licence_number": licence})
        body["driver_id"] = d.json()["id"]
    truck = c.post("/api/trucks", json=body).json()["id"]
    add_valid_documents(c, truck)
    return truck


def test_order_moves_across_the_board(auth_client, setup, db: Session) -> None:  # noqa: F811
    c = auth_client
    order = new_order(c, setup["route"], priority="urgent").json()
    assert order["number"].endswith("-00001") and order["customer"] == "Acme Ltd"
    oid = order["id"]
    assert stage(c, oid) == "pending"

    body = {"truck_id": setup["truck"], "bay_id": setup["bay"], **ISO}
    assigned = c.post(f"/api/orders/{oid}/assign", json=body)
    assert assigned.status_code == 200, assigned.text
    assert assigned.json()["stage"] == "assigned"
    booked = c.get(f"/api/schedules/{assigned.json()['schedule_id']}")
    assert booked.status_code == 200 and booked.json()["status"] == "scheduled"
    assert c.post(f"/api/orders/{oid}/assign", json=body).status_code == 409
    sid = assigned.json()["schedule_id"]

    for name, mins in (("arrived", 25), ("loading_started", 20), ("loading_finished", 5)):
        assert event(c, sid, name, NOW - timedelta(minutes=mins)).status_code == 200
    assert stage(c, oid) == "loading"
    assert c.post(f"/api/orders/{oid}/unassign").status_code == 409  # loading has happened

    other = c.post(
        "/api/routes",
        json={
            "origin": "Nairobi",
            "destination": "Thika",
            "distance_km": 45,
            "expected_duration_minutes": 60,
        },
    ).json()["id"]
    wrong = c.post("/api/dispatches", json={"schedule_id": sid, "route_id": other})
    assert wrong.status_code == 409 and order["number"] in wrong.json()["detail"]

    did = c.post("/api/dispatches", json={"schedule_id": sid, "route_id": setup["route"]}).json()[
        "id"
    ]
    assert stage(c, oid) == "dispatched"
    assert c.post(f"/api/dispatches/{did}/confirm-transit").status_code == 204
    assert c.post(f"/api/dispatches/{did}/confirm-transit").status_code == 409
    assert stage(c, oid) == "in_transit"
    assert c.post(f"/api/dispatches/{did}/notes", json={"body": "Called in"}).status_code == 204

    assert c.post(f"/api/dispatches/{did}/deliver", json={"received_by": "J. Doe"}).is_success
    assert stage(c, oid) == "delivered"
    trip = c.get(f"/api/dispatches/{did}/trip").json()
    assert trip["order"]["label"] == order["number"] and trip["received_by"] == "J. Doe"
    kinds = [e["kind"] for e in trip["timeline"]]
    assert {"order", "booking", "dispatch", "transit", "note", "delivered"} <= set(kinds)
    assert [e["at"] for e in trip["timeline"]] == sorted(e["at"] for e in trip["timeline"])
    assert db.scalar(select(AuditEvent.id).where(AuditEvent.action == "order.assigned"))


def test_position_report_confirms_transit(auth_client, setup) -> None:  # noqa: F811
    c = auth_client
    oid = new_order(c, setup["route"]).json()["id"]
    sid = c.post(
        f"/api/orders/{oid}/assign",
        json={"truck_id": setup["truck"], "bay_id": setup["bay"], **ISO},
    ).json()["schedule_id"]
    for name, mins in (("arrived", 25), ("loading_started", 20), ("loading_finished", 15)):
        event(c, sid, name, NOW - timedelta(minutes=mins))
    c.post(
        "/api/dispatches",
        json={
            "schedule_id": sid,
            "route_id": setup["route"],
            "dispatched_at": (NOW - timedelta(minutes=10)).isoformat(),
        },
    )
    c.post(f"/api/trucks/{setup['truck']}/positions", json={"latitude": -1, "longitude": 36})
    assert stage(c, oid) == "in_transit"


def test_odometer_gives_distance_travelled(auth_client, setup) -> None:  # noqa: F811
    c = auth_client
    c.patch(f"/api/trucks/{setup['truck']}", json={"odometer_km": 1000})
    oid = new_order(c, setup["route"]).json()["id"]
    sid = c.post(
        f"/api/orders/{oid}/assign",
        json={"truck_id": setup["truck"], "bay_id": setup["bay"], **ISO},
    ).json()["schedule_id"]
    for name, mins in (("arrived", 25), ("loading_started", 20), ("loading_finished", 15)):
        event(c, sid, name, NOW - timedelta(minutes=mins))
    did = c.post("/api/dispatches", json={"schedule_id": sid, "route_id": setup["route"]}).json()[
        "id"
    ]
    assert c.post(f"/api/dispatches/{did}/deliver", json={"odometer_km": 900}).status_code == 422
    assert c.post(f"/api/dispatches/{did}/deliver", json={"odometer_km": 1165}).is_success
    assert c.get(f"/api/dispatches/{did}/trip").json()["travelled_distance_km"] == 165
    assert c.get(f"/api/trucks/{setup['truck']}").json()["odometer_km"] == 1165


def test_candidates_suggest_smallest_eligible_truck(auth_client, setup) -> None:  # noqa: F811
    c = auth_client  # setup truck: 10 t
    add_truck(c, "KBB 200B", 30, "DL-BIG")
    small = add_truck(c, "KCC 300C", 5, "DL-SMALL")
    add_truck(c, "KDD 400D", 12)  # no driver
    oid = new_order(c, setup["route"], weight=8).json()["id"]
    rows = c.get(f"/api/orders/{oid}/candidates", params=ISO).json()
    assert [r["truck"]["label"] for r in rows if r["eligible"]] == ["KCA 204T", "KBB 200B"]
    assert rows[0]["suggested"] and sum(r["suggested"] for r in rows) == 1
    reasons = {r["truck"]["label"]: " ".join(r["reasons"]) for r in rows}
    assert "too small" in reasons["KCC 300C"] and "no driver" in reasons["KDD 400D"]
    r = c.post(f"/api/orders/{oid}/assign", json={"truck_id": small, "bay_id": setup["bay"], **ISO})
    assert r.status_code == 409 and "needs 8 t" in r.json()["detail"]


def test_unassign_and_cancel_release_the_truck(auth_client, setup) -> None:  # noqa: F811
    c = auth_client
    oid = new_order(c, setup["route"]).json()["id"]
    body = {"truck_id": setup["truck"], "bay_id": setup["bay"], **ISO}
    sid = c.post(f"/api/orders/{oid}/assign", json=body).json()["schedule_id"]
    assert c.post(f"/api/orders/{oid}/unassign").json()["stage"] == "pending"
    assert c.post(f"/api/orders/{oid}/assign", json=body).json()["schedule_id"] != sid
    r = c.post(f"/api/orders/{oid}/cancel", json={"reason": "Customer withdrew"})
    assert r.json()["stage"] == "cancelled"
    assert c.get("/api/orders/board").json()["orders"] == []
    other = new_order(c, setup["route"]).json()["id"]
    assert c.post(f"/api/orders/{other}/assign", json=body).status_code == 200


def test_cancelled_booking_returns_order_to_pending(auth_client, setup) -> None:  # noqa: F811
    c = auth_client
    oid = new_order(c, setup["route"]).json()["id"]
    sid = c.post(
        f"/api/orders/{oid}/assign",
        json={"truck_id": setup["truck"], "bay_id": setup["bay"], **ISO},
    ).json()["schedule_id"]
    assert c.post(f"/api/schedules/{sid}/cancel").status_code == 200
    assert stage(c, oid) == "pending"


def test_viewers_can_read_the_board_but_not_change_it(auth_client, setup, make_user) -> None:  # noqa: F811
    c = auth_client
    oid = new_order(c, setup["route"]).json()["id"]
    make_user("viewer", role=Role.VIEWER)
    c.post("/api/auth/login", json={"username": "viewer", "password": TEST_PASSWORD})
    assert c.get("/api/orders/board").status_code == 200
    assert new_order(c, setup["route"]).status_code == 403
    assert c.post(f"/api/orders/{oid}/cancel", json={"reason": "nope"}).status_code == 403


def test_sample_orders_are_removed_with_sample_data(db: Session) -> None:
    load_sample_data(db)
    assert db.scalar(select(DeliveryOrder.id))
    clear_sample_data(db)
    assert db.scalar(select(DeliveryOrder.id)) is None
