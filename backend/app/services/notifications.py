"""Send new alerts to phones (Web Push) and email.

Delivery is run by the background worker. Each alert is claimed before sending, so several
workers never send it twice; a failed send is logged and not retried."""

import base64
import json
import logging
import smtplib
from datetime import UTC, datetime
from email.message import EmailMessage
from urllib.parse import urlsplit

from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from pywebpush import WebPushException, webpush
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from ..config import get_settings
from ..models import (
    Alert,
    AlertSeverity,
    AlertStatus,
    NotificationPreference,
    PushSubscription,
    Role,
    User,
    UserStatus,
    Workspace,
)
from .alerts import CARE_TYPES, link_for

log = logging.getLogger("logitrack.notifications")
# The server posts to whatever address a browser registers, so only real push services.
PUSH_HOSTS = (
    "fcm.googleapis.com",
    "updates.push.services.mozilla.com",
    ".push.apple.com",
    ".notify.windows.com",
)
MAX_INDIVIDUAL = 3  # above this, one summary is sent instead


def allowed_endpoint(url: str) -> bool:
    parts = urlsplit(url)
    host = parts.hostname or ""
    return (
        parts.scheme == "https"
        and parts.port in (None, 443)
        and any(host.endswith(h) if h.startswith(".") else host == h for h in PUSH_HOSTS)
    )


def push_configured() -> bool:
    s = get_settings()
    return bool(s.vapid_public_key and s.vapid_private_key)


def email_configured() -> bool:
    s = get_settings()
    return bool(s.smtp_host and s.smtp_from)


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def generate_vapid_keys() -> tuple[str, str]:
    key = ec.generate_private_key(ec.SECP256R1())
    public = key.public_key().public_bytes(Encoding.X962, PublicFormat.UncompressedPoint)
    return _b64(public), _b64(key.private_numbers().private_value.to_bytes(32, "big"))


def send_push(db: Session, sub: PushSubscription, title: str, body: str, url: str) -> bool:
    s = get_settings()
    try:
        webpush(
            {"endpoint": sub.endpoint, "keys": {"p256dh": sub.p256dh, "auth": sub.auth}},
            data=json.dumps({"title": title, "body": body, "url": url}),
            vapid_private_key=s.vapid_private_key,
            vapid_claims={"sub": s.vapid_contact},
            timeout=10,
            ttl=24 * 3600,
        )
    except WebPushException as exc:
        status = getattr(exc.response, "status_code", None)
        if status in (404, 410):  # the browser dropped the subscription
            db.delete(sub)
        else:
            log.warning("Push delivery failed (status %s)", status)
        return False
    except Exception as exc:  # one bad device must not stop the others
        log.warning("Push delivery failed (%s)", type(exc).__name__)
        return False
    return True


def send_email(to: str, subject: str, body: str) -> bool:
    s = get_settings()
    message = EmailMessage()
    message["From"], message["To"] = s.smtp_from, to
    message["Subject"] = " ".join(subject.split())
    message.set_content(body)
    try:
        with smtplib.SMTP(s.smtp_host, s.smtp_port, timeout=15) as smtp:
            smtp.starttls()
            if s.smtp_username:
                smtp.login(s.smtp_username, s.smtp_password or "")
            smtp.send_message(message)
    except Exception as exc:
        log.warning("Email delivery failed (%s)", type(exc).__name__)
        return False
    return True


def _messages(alerts: list[Alert]) -> list[tuple[str, str, str]]:
    if len(alerts) <= MAX_INDIVIDUAL:
        return [(a.title, a.message, link_for(a)) for a in alerts]
    titles = "; ".join(a.title for a in alerts[:3])
    return [(f"{len(alerts)} new fleet alerts", f"{titles} and more.", "/alerts")]


def deliver_pending(db: Session, now: datetime | None = None) -> dict[str, int]:
    now = now or datetime.now(UTC)
    claimed = db.scalars(
        update(Alert)
        .where(Alert.notified_at.is_(None), Alert.status == AlertStatus.OPEN)
        .values(notified_at=now)
        .returning(Alert.id)
    ).all()
    db.commit()
    stats = {"pushes_sent": 0, "emails_sent": 0}
    if not claimed or not (push_configured() or email_configured()):
        return stats
    alerts = db.scalars(
        select(Alert)
        .where(Alert.id.in_(claimed), Alert.severity != AlertSeverity.INFO)
        .order_by(Alert.severity, Alert.id)
    ).all()
    prefs = {p.user_id: p for p in db.scalars(select(NotificationPreference))}
    devices: dict[int, list[PushSubscription]] = {}
    for sub in db.scalars(select(PushSubscription)):
        devices.setdefault(sub.user_id, []).append(sub)
    for user in db.scalars(select(User).where(User.status == UserStatus.ACTIVE)):
        pref = prefs.get(user.id)
        email = email_configured() and pref is not None and pref.email_enabled
        mine = devices.get(user.id, []) if push_configured() else []
        if not (mine or email) or not user.can_access(Workspace.LOGISTICS):
            continue
        critical_only = pref is None or pref.min_severity == "critical"
        wanted = [
            a
            for a in alerts
            if (not critical_only or a.severity == AlertSeverity.CRITICAL)
            and (user.role != Role.VIEWER or a.alert_type not in CARE_TYPES)
        ]
        for title, body, url in _messages(wanted) if wanted else []:
            for sub in list(mine):
                stats["pushes_sent"] += send_push(db, sub, title, body, url)
            if email:
                stats["emails_sent"] += send_email(user.email, f"LogiTrack: {title}", body)
    db.commit()
    return stats
