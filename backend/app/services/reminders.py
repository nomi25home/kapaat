"""Warranty and overdue check-out reminders, by email digest and webhook event.

`run_reminders(db, now)` is the whole job and takes the clock as an argument so tests can pin it.
Every reminder has a stable key; a row in `reminders_sent` per (key, recipient) makes reruns safe.
"""

import asyncio
import logging
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload, selectinload

from ..config import get_settings
from ..db import session_factory
from ..models import AppSetting, Bin, Checkout, Item, ReminderSent, User, Zone, utcnow
from . import mail
from .events import record
from .serialize import item_snapshot

log = logging.getLogger("kapaat.reminders")

SETTINGS_KEY = "reminders"
DEFAULTS = {"enabled": True, "warranty_days": 30, "hour": 8}
LOCK_ID = 8_472_001  # arbitrary, constant: pg advisory lock for the reminder job
POLL_SECONDS = 15 * 60
CATCH_UP_DAYS = 7  # an "expired" reminder is still sent if the server was down on the day itself


@dataclass
class Reminder:
    key: str
    kind: str  # warranty_soon | warranty_expired | checkout_overdue
    item: Item
    line: str
    borrower_id: int | None = None
    extra: dict = field(default_factory=dict)


@dataclass
class RunResult:
    emails: int = 0
    webhook_events: int = 0
    warranty: int = 0
    overdue: int = 0
    skipped: bool = False

    def as_dict(self) -> dict:
        return self.__dict__.copy()


def config(db: Session) -> dict:
    row = db.get(AppSetting, SETTINGS_KEY)
    return {**DEFAULTS, **(row.value if row else {})}


def save_config(db: Session, values: dict) -> dict:
    row = db.get(AppSetting, SETTINGS_KEY) or AppSetting(key=SETTINGS_KEY, value={})
    row.value = {**DEFAULTS, **(row.value or {}), **values}
    db.merge(row)
    return {**DEFAULTS, **row.value}


def zone() -> ZoneInfo:
    try:
        return ZoneInfo(get_settings().tz or "UTC")
    except (ZoneInfoNotFoundError, ValueError):
        return ZoneInfo("UTC")


def _where(item: Item) -> str:
    if not item.bin:
        return "not in a bin"
    parts = [item.bin.code]
    if item.bin.zone:
        parts.append(f"{item.bin.zone.room.name} › {item.bin.zone.name}")
    return " · ".join(parts)


def _fmt(d: date) -> str:
    return f"{d:%a %d %b %Y}"


def due_reminders(db: Session, today: date, warranty_days: int) -> list[Reminder]:
    load = (joinedload(Item.bin).joinedload(Bin.zone).joinedload(Zone.room), selectinload(Item.tags))
    out: list[Reminder] = []

    horizon = today + timedelta(days=warranty_days)
    for item in db.scalars(
        select(Item)
        .options(*load)
        .where(
            Item.status == "active",
            Item.warranty_expires.is_not(None),
            Item.warranty_expires >= today - timedelta(days=CATCH_UP_DAYS),
            Item.warranty_expires <= horizon,
        )
        .order_by(Item.warranty_expires, Item.id)
    ).unique():
        ends = item.warranty_expires
        if ends <= today:
            out.append(
                Reminder(
                    key=f"warranty_expired:{item.id}:{ends}",
                    kind="warranty_expired",
                    item=item,
                    line=f"{item.name} — warranty ended {_fmt(ends)} ({_where(item)})",
                )
            )
        else:
            days = (ends - today).days
            out.append(
                Reminder(
                    key=f"warranty_soon:{item.id}:{ends}",
                    kind="warranty_soon",
                    item=item,
                    line=f"{item.name} — warranty ends {_fmt(ends)}, in {days} day{'s' if days != 1 else ''} ({_where(item)})",
                    extra={"days_left": days},
                )
            )

    tz = zone()
    for co in db.scalars(
        select(Checkout)
        .options(joinedload(Checkout.user))
        .where(Checkout.in_at.is_(None), Checkout.due_at.is_not(None))
        .order_by(Checkout.due_at)
    ):
        due_day = co.due_at.astimezone(tz).date()
        if due_day >= today:
            continue
        days_late = (today - due_day).days
        week = (days_late - 1) // 7  # day 1 overdue, then weekly
        item = db.scalars(select(Item).options(*load).where(Item.id == co.item_id)).unique().one()
        who = (co.user.name or co.user.email) if co.user else "someone"
        out.append(
            Reminder(
                key=f"overdue:{co.id}:w{week}",
                kind="checkout_overdue",
                item=item,
                line=f"{item.name} — with {who}, due back {_fmt(due_day)} ({days_late} day{'s' if days_late != 1 else ''} late)",
                borrower_id=co.user_id,
                extra={"due": due_day.isoformat(), "days_late": days_late, "borrower": who},
            )
        )
    return out


def _claim(db: Session, key: str, recipient: str) -> bool:
    """Record that `recipient` got `key`. False if it already had it."""
    try:
        with db.begin_nested():
            db.add(ReminderSent(key=key, recipient=recipient))
        return True
    except IntegrityError:
        return False


def _digest_text(user: User, overdue: list[Reminder], warranty: list[Reminder]) -> tuple[str, str]:
    base = get_settings().public_url
    parts = []
    if overdue:
        parts.append(
            "Checked out and overdue:\n"
            + "\n".join(f"  • {r.line}\n    {base}/i/{r.item.id}" for r in overdue)
        )
    if warranty:
        parts.append("Warranties:\n" + "\n".join(f"  • {r.line}\n    {base}/i/{r.item.id}" for r in warranty))
    count = len(overdue) + len(warranty)
    subject = f"Kapaat: {count} reminder{'s' if count != 1 else ''}"
    body = (
        f"Hi {user.name or user.email},\n\n"
        + "\n\n".join(parts)
        + f"\n\nChange which reminders you get under More → You in Kapaat ({base}/more).\n"
    )
    return subject, body


def run_reminders(db: Session, now: datetime | None = None) -> RunResult:
    """Send everything due that hasn't been sent. Safe to call repeatedly and from several processes."""
    now = now or utcnow()
    result = RunResult()
    if db.bind.dialect.name == "postgresql" and not db.scalar(
        text("SELECT pg_try_advisory_xact_lock(:id)"), {"id": LOCK_ID}
    ):
        result.skipped = True
        return result

    cfg = config(db)
    today = now.astimezone(zone()).date()
    due = due_reminders(db, today, int(cfg["warranty_days"]))
    result.warranty = sum(r.kind != "checkout_overdue" for r in due)
    result.overdue = sum(r.kind == "checkout_overdue" for r in due)

    # Webhook: one event per reminder, ever.
    for r in due:
        if _claim(db, r.key, "webhook"):
            record(db, None, "reminder", r.item.id, r.kind.replace("warranty_soon", "warranty_expiring"),
                   {**item_snapshot(r.item), **r.extra})  # fmt: skip
            result.webhook_events += 1

    # Email: one digest per person with only what they haven't had yet.
    users = db.scalars(select(User).where(User.active.is_(True))).all()
    for user in users:
        overdue = [
            r
            for r in due
            if r.kind == "checkout_overdue"
            and user.notify_overdue
            and (r.borrower_id == user.id or user.role == "admin")
        ]
        warranty = [r for r in due if r.kind != "checkout_overdue" and user.wants_warranty]
        recipient = f"user:{user.id}"
        try:
            # One savepoint per person: if their email fails, their claims roll back and they get it next run.
            with db.begin_nested():
                overdue = [r for r in overdue if _claim(db, r.key, recipient)]
                warranty = [r for r in warranty if _claim(db, r.key, recipient)]
                if not (overdue or warranty):
                    continue
                subject, body = _digest_text(user, overdue, warranty)
                mail.send_digest(user.email, subject, body)
        except Exception:
            log.exception("reminder email to %s failed; will retry next run", user.email)
            continue
        result.emails += 1

    save_config(db, {"last_run": now.isoformat(), "last_result": result.as_dict()})
    db.commit()
    return result


def should_run(cfg: dict, now: datetime) -> bool:
    if not cfg.get("enabled", True):
        return False
    local = now.astimezone(zone())
    last = cfg.get("last_run")
    ran_today = bool(last) and datetime.fromisoformat(last).astimezone(zone()).date() == local.date()
    return local.hour >= int(cfg.get("hour", 8)) and not ran_today


async def worker(stop: asyncio.Event) -> None:
    def tick() -> None:
        with session_factory()() as db:
            if should_run(config(db), utcnow()):
                result = run_reminders(db)
                log.info("reminders sent: %s", result.as_dict())

    while not stop.is_set():
        try:
            await asyncio.to_thread(tick)
        except Exception:
            log.exception("reminder run failed")
        try:
            await asyncio.wait_for(stop.wait(), timeout=POLL_SECONDS)
        except TimeoutError:
            pass
