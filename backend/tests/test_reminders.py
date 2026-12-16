from datetime import UTC, date, datetime, timedelta

import pytest
from sqlalchemy import update

from app.db import session_factory
from app.models import Checkout
from app.services import reminders


@pytest.fixture
def sent(monkeypatch):
    """Capture reminder emails instead of sending them."""
    box: list[tuple[str, str, str]] = []
    monkeypatch.setattr(
        reminders.mail, "send_digest", lambda to, subject, body: box.append((to, subject, body))
    )
    return box


def run(at: datetime):
    with session_factory()() as db:
        return reminders.run_reminders(db, at).as_dict()


NOON = datetime(2026, 6, 1, 12, 0, tzinfo=UTC)  # "today" in these tests is 2026-06-01 (TZ=UTC)


def item(api, **kw):
    return api.post("/api/items", json={"name": "Thing", **kw}).json()


def test_warranty_soon_then_expiry_day_once_each(admin, sent):
    item(admin, name="TV", warranty_expires="2026-06-20")
    item(admin, name="Far away", warranty_expires="2026-09-01")
    r = run(NOON)
    assert (r["warranty"], r["emails"], r["webhook_events"]) == (1, 1, 1)
    to, subject, body = sent[-1]
    assert to == "admin@example.com" and subject == "Kapaat: 1 reminder"
    assert "TV — warranty ends Sat 20 Jun 2026, in 19 days" in body and "Far away" not in body

    assert run(NOON + timedelta(hours=3))["emails"] == 0  # same day, nothing new
    assert run(NOON + timedelta(days=5))["emails"] == 0  # still "soon", already told

    r = run(datetime(2026, 6, 20, 9, tzinfo=UTC))
    assert r["emails"] == 1 and "warranty ended" in sent[-1][2]
    assert run(datetime(2026, 6, 21, 9, tzinfo=UTC))["emails"] == 0


def test_expired_warranty_caught_up_within_a_week_only(admin, sent):
    item(admin, name="Recent", warranty_expires="2026-05-28")
    item(admin, name="Old", warranty_expires="2026-04-01")
    run(NOON)
    body = sent[-1][2]
    assert "Recent — warranty ended" in body and "Old" not in body


def test_retired_items_are_ignored(admin, sent):
    i = item(admin, warranty_expires="2026-06-10")
    admin.post(f"/api/items/{i['id']}/retire", json={"reason": "Lost"})
    assert run(NOON)["warranty"] == 0 and sent == []


def _overdue(admin, member, due: date):
    i = item(admin, name="Ladder")
    r = member.post(f"/api/items/{i['id']}/checkout", json={"note": "gutters"})
    assert r.status_code == 200
    with session_factory()() as db:
        db.execute(update(Checkout).values(due_at=datetime(due.year, due.month, due.day, 23, 59, tzinfo=UTC)))
        db.commit()
    return i


def test_overdue_goes_to_borrower_and_admin_day_one_then_weekly(admin, member, sent):
    _overdue(admin, member, date(2026, 5, 31))
    r = run(NOON)
    assert r["overdue"] == 1 and r["emails"] == 2
    assert {to for to, _, _ in sent} == {"admin@example.com", "member@example.com"}
    assert "Ladder — with member, due back Sun 31 May 2026 (1 day late)" in sent[-1][2]

    sent.clear()
    for day in range(2, 8):  # days 2–7 late: quiet
        assert run(datetime(2026, 6, day, 9, tzinfo=UTC))["emails"] == 0
    assert run(datetime(2026, 6, 8, 9, tzinfo=UTC))["emails"] == 2  # 8 days late: weekly nudge
    assert "8 days late" in sent[-1][2]


def test_not_overdue_on_the_due_day_or_after_check_in(admin, member, sent):
    i = _overdue(admin, member, date(2026, 6, 1))
    assert run(NOON)["overdue"] == 0
    admin.post(f"/api/items/{i['id']}/checkin")
    assert run(NOON + timedelta(days=3))["overdue"] == 0 and sent == []


def test_preferences(admin, member, sent):
    item(admin, warranty_expires="2026-06-10")
    _overdue(admin, member, date(2026, 5, 20))
    # Member: overdue on by default, warranty off by default. Admin turns overdue off.
    assert member.get("/api/auth/me").json()["user"]["wants_warranty"] is False
    admin.patch("/api/me", json={"notify_overdue": False})
    member.patch("/api/me", json={"notify_warranty": True})
    run(NOON)
    by = {to: body for to, _, body in sent}
    assert "Ladder" not in by["admin@example.com"] and "warranty" in by["admin@example.com"]
    assert "Ladder" in by["member@example.com"] and "warranty" in by["member@example.com"]


def test_webhook_events(admin, member, sent):
    admin.put("/api/settings/webhook", json={"url": "https://hooks.example/k", "enabled": True})
    item(admin, name="TV", warranty_expires="2026-06-10")
    _overdue(admin, member, date(2026, 5, 30))
    run(NOON)
    from sqlalchemy import select

    from app.models import Event

    with session_factory()() as db:
        events = db.scalars(select(Event).where(Event.entity == "reminder").order_by(Event.id)).all()
        got = {(e.action, e.payload["name"]) for e in events}
        assert got == {("warranty_expiring", "TV"), ("checkout_overdue", "Ladder")}
        assert all(e.delivered_at is None for e in events)  # queued for delivery
        overdue = next(e for e in events if e.action == "checkout_overdue")
        assert overdue.payload["days_late"] == 2 and overdue.payload["borrower"] == "member"
    run(NOON + timedelta(hours=1))
    with session_factory()() as db:
        assert db.scalar(select(Event.id).where(Event.entity == "reminder").offset(2)) is None


def test_failed_email_is_retried_next_run(admin, monkeypatch):
    item(admin, warranty_expires="2026-06-10")
    calls = []

    def flaky(to, subject, body):
        calls.append(to)
        if len(calls) == 1:
            raise OSError("smtp down")

    monkeypatch.setattr(reminders.mail, "send_digest", flaky)
    assert run(NOON)["emails"] == 0
    assert run(NOON + timedelta(minutes=5))["emails"] == 1
    assert run(NOON + timedelta(minutes=10))["emails"] == 0


def test_should_run_once_a_day_after_the_hour():
    cfg = {"enabled": True, "hour": 8}
    assert not reminders.should_run(cfg, datetime(2026, 6, 1, 7, 59, tzinfo=UTC))
    assert reminders.should_run(cfg, datetime(2026, 6, 1, 8, 0, tzinfo=UTC))
    ran = {**cfg, "last_run": datetime(2026, 6, 1, 8, 5, tzinfo=UTC).isoformat()}
    assert not reminders.should_run(ran, datetime(2026, 6, 1, 20, 0, tzinfo=UTC))
    assert reminders.should_run(ran, datetime(2026, 6, 2, 9, 0, tzinfo=UTC))
    assert not reminders.should_run({**cfg, "enabled": False}, datetime(2026, 6, 1, 9, tzinfo=UTC))


def test_respects_instance_timezone(monkeypatch):
    from app.config import get_settings

    monkeypatch.setattr(get_settings(), "tz", "Asia/Kolkata")
    # 03:00 UTC is 08:30 in India: it's after 8am there.
    assert reminders.should_run({"enabled": True, "hour": 8}, datetime(2026, 6, 1, 3, 0, tzinfo=UTC))
    monkeypatch.setattr(get_settings(), "tz", "Not/AZone")
    assert reminders.zone().key == "UTC"


def test_advisory_lock_skips_concurrent_run(admin, sent):
    from sqlalchemy import text

    item(admin, warranty_expires="2026-06-10")
    with session_factory()() as holder:
        holder.execute(text("SELECT pg_advisory_lock(:id)"), {"id": reminders.LOCK_ID})
        try:
            assert run(NOON)["skipped"] is True and sent == []
        finally:
            holder.execute(text("SELECT pg_advisory_unlock(:id)"), {"id": reminders.LOCK_ID})
    assert run(NOON)["emails"] == 1


def test_admin_settings_and_send_now(admin, member, sent):
    assert member.get("/api/settings/reminders").status_code == 403
    assert member.post("/api/settings/reminders/run").status_code == 403
    cfg = admin.get("/api/settings/reminders").json()
    assert (cfg["enabled"], cfg["warranty_days"], cfg["hour"], cfg["tz"]) == (True, 30, 8, "UTC")
    assert admin.put("/api/settings/reminders", json={"warranty_days": 0}).status_code == 422
    assert (
        admin.put("/api/settings/reminders", json={"warranty_days": 90, "hour": 7}).json()["warranty_days"]
        == 90
    )
    assert admin.get("/api/auth/features").json()["warranty_days"] == 90
    soon = (date.today() + timedelta(days=60)).isoformat()
    item(admin, warranty_expires=soon)
    r = admin.post("/api/settings/reminders/run").json()
    assert r["warranty"] == 1 and r["emails"] == 1
    assert admin.get("/api/settings/reminders").json()["last_result"]["emails"] == 1


def test_overdue_filter(admin, member):
    _overdue(admin, member, date.today() - timedelta(days=2))
    item(admin, name="Hammer")
    assert [i["name"] for i in admin.get("/api/items", params={"overdue": True}).json()] == ["Ladder"]
