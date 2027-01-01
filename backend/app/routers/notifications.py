"""A user's own notification settings and devices."""

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Request, status
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..audit import record_event
from ..config import get_settings
from ..db import get_db
from ..deps import get_current_user
from ..models import NotificationPreference, PushSubscription, User
from ..services.notifications import (
    allowed_endpoint,
    email_configured,
    push_configured,
    send_email,
    send_push,
)
from ..services.operations import commit, invalid, not_found

router = APIRouter(prefix="/api/notifications", tags=["notifications"])
Me = Annotated[User, Depends(get_current_user)]
DB = Annotated[Session, Depends(get_db)]
MAX_DEVICES = 10


class Preference(BaseModel):
    min_severity: Literal["warning", "critical"] = "critical"
    email_enabled: bool = False


class Keys(BaseModel):
    p256dh: str = Field(min_length=20, max_length=200, pattern=r"^[A-Za-z0-9_\-=]+$")
    auth: str = Field(min_length=8, max_length=100, pattern=r"^[A-Za-z0-9_\-=]+$")


class SubscriptionIn(BaseModel):
    endpoint: str = Field(max_length=1000)
    keys: Keys
    device: str = Field(default="Browser", max_length=120)

    @field_validator("endpoint")
    @classmethod
    def known_service(cls, v: str) -> str:
        if not allowed_endpoint(v):
            raise ValueError("Not a recognised browser push service")
        return v


class Device(BaseModel):
    id: int
    device: str
    endpoint: str


class Settings(BaseModel):
    push_configured: bool
    email_configured: bool
    public_key: str | None
    email: str
    preference: Preference
    devices: list[Device]


def _devices(db: Session, user: User) -> list[PushSubscription]:
    return list(
        db.scalars(
            select(PushSubscription)
            .where(PushSubscription.user_id == user.id)
            .order_by(PushSubscription.id)
        )
    )


@router.get("/settings", response_model=Settings)
def settings(db: DB, user: Me) -> Settings:
    pref = db.get(NotificationPreference, user.id)
    return Settings(
        push_configured=push_configured(),
        email_configured=email_configured(),
        public_key=get_settings().vapid_public_key if push_configured() else None,
        email=user.email,
        preference=Preference.model_validate(pref, from_attributes=True) if pref else Preference(),
        devices=[Device(id=d.id, device=d.device, endpoint=d.endpoint) for d in _devices(db, user)],
    )


@router.put("/preference", response_model=Preference)
def set_preference(body: Preference, db: DB, user: Me) -> Preference:
    pref = db.get(NotificationPreference, user.id) or NotificationPreference(user_id=user.id)
    pref.min_severity, pref.email_enabled = body.min_severity, body.email_enabled
    db.add(pref)
    commit(db)
    return body


@router.post("/devices", status_code=status.HTTP_204_NO_CONTENT)
def subscribe(body: SubscriptionIn, request: Request, db: DB, user: Me) -> None:
    if not push_configured():
        raise invalid("Phone notifications are not configured on this server")
    sub = db.scalar(select(PushSubscription).where(PushSubscription.endpoint == body.endpoint))
    if sub is None:
        if len(_devices(db, user)) >= MAX_DEVICES:
            raise invalid(f"Remove a device first; the limit is {MAX_DEVICES}")
        sub = PushSubscription(endpoint=body.endpoint)
        db.add(sub)
    # The same browser signing in as someone else moves to that person.
    sub.user_id, sub.device = user.id, body.device
    sub.p256dh, sub.auth = body.keys.p256dh, body.keys.auth
    record_event(
        db,
        action="notifications.device_added",
        entity_type="user",
        entity_id=user.id,
        actor=user,
        request=request,
        summary=f"Notifications enabled on {body.device}",
    )
    commit(db)


@router.delete("/devices/{device_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_device(device_id: int, db: DB, user: Me) -> None:
    sub = db.get(PushSubscription, device_id)
    if sub is None or sub.user_id != user.id:
        raise not_found("Device")
    db.delete(sub)
    commit(db)


@router.post("/test")
def test(db: DB, user: Me) -> dict[str, int]:
    """Send a test message to the caller's own devices and email."""
    title, body = "LogiTrack test notification", "Notifications are working."
    pushes = 0
    if push_configured():
        pushes = sum(send_push(db, d, title, body, "/notifications") for d in _devices(db, user))
    pref = db.get(NotificationPreference, user.id)
    emails = int(
        bool(email_configured() and pref and pref.email_enabled)
        and send_email(user.email, title, body)
    )
    commit(db)
    return {"pushes_sent": pushes, "emails_sent": emails}
