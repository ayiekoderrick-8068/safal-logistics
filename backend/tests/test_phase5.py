"""Phase 5: fleet analytics, export and notifications."""

from datetime import UTC, datetime

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import Alert, AlertSeverity, AlertStatus, AlertType, PushSubscription, Role
from app.routers import alerts as alerts_router
from app.services import notifications
from tests.conftest import TEST_PASSWORD
from tests.test_drivers import dispatch
from tests.test_workflow import setup  # noqa: F401

NOW = datetime.now(UTC)
ENDPOINT = "https://fcm.googleapis.com/fcm/send/abc"
SUB = {"endpoint": ENDPOINT, "keys": {"p256dh": "A" * 60, "auth": "B" * 20}, "device": "Phone"}


@pytest.fixture
def push_on(monkeypatch):
    public, private = notifications.generate_vapid_keys()
    monkeypatch.setattr(get_settings(), "vapid_public_key", public)
    monkeypatch.setattr(get_settings(), "vapid_private_key", private)
    sent = []
    monkeypatch.setattr(notifications, "webpush", lambda *a, **kw: sent.append(kw["data"]))
    return sent


def add_alert(db: Session, key: str, severity=AlertSeverity.CRITICAL, kind=AlertType.VEHICLE_FAULT):
    db.add(
        Alert(
            dedup_key=key,
            alert_type=kind,
            severity=severity,
            status=AlertStatus.OPEN,
            title=key,
            message="detail",
            first_seen_at=NOW,
            last_seen_at=NOW,
        )
    )
    db.commit()


def test_analytics_and_export(auth_client, setup) -> None:  # noqa: F811
    c = auth_client
    did = dispatch(c, setup)
    assert c.get("/api/fleet-analytics").json()["now"]["in_transit"] == 1
    c.post(f"/api/dispatches/{did}/deliver", json={})
    c.post(
        "/api/fuel",
        json={
            "truck_id": setup["truck"],
            "filled_at": NOW.isoformat(),
            "litres": 10,
            "total_cost": 1800,
            "odometer_km": 5,
        },
    )
    data = c.get("/api/fleet-analytics").json()
    assert data["totals"]["completed_deliveries"] == 1 and data["totals"]["on_time_pct"] == 100
    assert data["totals"]["fuel_cost"] == 1800 and data["totals"]["distance_km"] > 0
    assert data["previous"]["completed_deliveries"] == 0
    assert data["now"]["pending_deliveries"] == 0
    assert sum(b["deliveries"] for b in data["trend"]) == 1
    csv = c.get("/api/fleet-analytics/export.csv")
    assert csv.status_code == 200 and "KCA 204T" in csv.text
    assert c.get("/api/fleet-analytics/export.xlsx").content[:2] == b"PK"
    assert c.get("/api/fleet-analytics?start=2027-01-02&end=2027-01-01").status_code == 422


def test_viewer_sees_no_costs_or_care_alerts(
    auth_client, setup, make_user, db, monkeypatch
) -> None:  # noqa: F811
    # A hand-made alert has no underlying condition, so a refresh would resolve it.
    monkeypatch.setattr(alerts_router, "_refresh_on_read", lambda db: None)
    c = auth_client
    add_alert(db, "fault")
    assert "vehicle_fault" in c.get("/api/alerts/summary").text
    make_user("viewer", role=Role.VIEWER)
    c.post("/api/auth/login", json={"username": "viewer", "password": TEST_PASSWORD})
    data = c.get("/api/fleet-analytics").json()
    assert data["totals"]["fuel_cost"] is None and not data["costs_visible"]
    assert c.get("/api/fleet-analytics/export.csv").status_code == 403
    assert "vehicle_fault" not in c.get("/api/alerts/summary").text
    assert "vehicle_fault" not in c.get("/api/alerts").text


def test_only_real_push_services_are_accepted(auth_client, push_on) -> None:
    for bad in (
        "http://fcm.googleapis.com/x",
        "https://localhost/x",
        "https://fcm.googleapis.com.evil.test/x",
        "https://fcm.googleapis.com:8443/x",
    ):
        r = auth_client.post("/api/notifications/devices", json={**SUB, "endpoint": bad})
        assert r.status_code == 422, bad
    assert auth_client.post("/api/notifications/devices", json=SUB).status_code == 204
    assert len(auth_client.get("/api/notifications/settings").json()["devices"]) == 1
    assert auth_client.post("/api/notifications/test").json()["pushes_sent"] == 1


def test_alerts_are_sent_once_at_the_chosen_severity(auth_client, db, push_on) -> None:
    auth_client.post("/api/notifications/devices", json=SUB)
    add_alert(db, "urgent")
    add_alert(db, "minor", AlertSeverity.WARNING)
    assert notifications.deliver_pending(db)["pushes_sent"] == 1
    assert "urgent" in push_on[0]
    assert notifications.deliver_pending(db)["pushes_sent"] == 0
    auth_client.put("/api/notifications/preference", json={"min_severity": "warning"})
    for n in range(5):
        add_alert(db, f"w{n}", AlertSeverity.WARNING)
    assert notifications.deliver_pending(db)["pushes_sent"] == 1  # one summary
    assert "5 new fleet alerts" in push_on[-1]


def test_gone_subscriptions_are_removed(auth_client, db, push_on, monkeypatch) -> None:
    auth_client.post("/api/notifications/devices", json=SUB)

    class Gone:
        status_code = 410

    def refuse(*a, **kw):
        raise notifications.WebPushException("gone", response=Gone())

    monkeypatch.setattr(notifications, "webpush", refuse)
    add_alert(db, "urgent")
    notifications.deliver_pending(db)
    assert db.scalar(select(PushSubscription.id)) is None
