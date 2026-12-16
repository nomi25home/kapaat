from datetime import UTC, date, datetime
from decimal import Decimal

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    Column,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    Numeric,
    Sequence,
    String,
    Table,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base

JsonType = JSON().with_variant(JSONB(), "postgresql")


def utcnow() -> datetime:
    return datetime.now(UTC)


Timestamp = DateTime(timezone=True)

bin_code_seq = Sequence("bin_code_seq", start=1)


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(320), unique=True)
    name: Mapped[str] = mapped_column(String(120), default="")
    role: Mapped[str] = mapped_column(String(16), default="member")  # admin | member
    active: Mapped[bool] = mapped_column(default=True)
    created_at: Mapped[datetime] = mapped_column(Timestamp, default=utcnow)
    last_login_at: Mapped[datetime | None] = mapped_column(Timestamp)
    # Reminder emails. notify_warranty None means "default for the role" (on for admins, off for members).
    notify_warranty: Mapped[bool | None] = mapped_column(Boolean)
    notify_overdue: Mapped[bool] = mapped_column(Boolean, default=True, server_default=text("true"))

    @property
    def wants_warranty(self) -> bool:
        return self.notify_warranty if self.notify_warranty is not None else self.role == "admin"


class LoginCode(Base):
    __tablename__ = "login_codes"
    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(320), index=True)
    code_hash: Mapped[str] = mapped_column(String(128))
    expires_at: Mapped[datetime] = mapped_column(Timestamp)
    attempts: Mapped[int] = mapped_column(default=0)
    used: Mapped[bool] = mapped_column(default=False)
    created_at: Mapped[datetime] = mapped_column(Timestamp, default=utcnow)


class Passkey(Base):
    __tablename__ = "passkeys"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(80), default="Passkey")
    credential_id: Mapped[bytes] = mapped_column(LargeBinary, unique=True)
    public_key: Mapped[bytes] = mapped_column(LargeBinary)
    sign_count: Mapped[int] = mapped_column(BigInteger, default=0)
    created_at: Mapped[datetime] = mapped_column(Timestamp, default=utcnow)


class ApiToken(Base):
    __tablename__ = "api_tokens"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(80))
    token_hash: Mapped[str] = mapped_column(String(128), unique=True)
    scope: Mapped[str] = mapped_column(String(8), default="read")  # read | write
    created_at: Mapped[datetime] = mapped_column(Timestamp, default=utcnow)
    last_used_at: Mapped[datetime | None] = mapped_column(Timestamp)
    user: Mapped[User] = relationship()


class Room(Base):
    __tablename__ = "rooms"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(80), unique=True)
    notes: Mapped[str] = mapped_column(Text, default="")
    zones: Mapped[list["Zone"]] = relationship(back_populates="room", order_by="Zone.name")


class Zone(Base):
    __tablename__ = "zones"
    __table_args__ = (UniqueConstraint("room_id", "name"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    room_id: Mapped[int] = mapped_column(ForeignKey("rooms.id", ondelete="RESTRICT"), index=True)
    name: Mapped[str] = mapped_column(String(80))
    room: Mapped[Room] = relationship(back_populates="zones")


class Bin(Base):
    __tablename__ = "bins"
    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(32), unique=True)
    name: Mapped[str] = mapped_column(String(120), default="")
    zone_id: Mapped[int | None] = mapped_column(ForeignKey("zones.id", ondelete="RESTRICT"), index=True)
    color: Mapped[str] = mapped_column(String(9), default="#4cd7f6")
    notes: Mapped[str] = mapped_column(Text, default="")
    photo: Mapped[str | None] = mapped_column(String(80))
    status: Mapped[str] = mapped_column(String(10), default="active")
    created_at: Mapped[datetime] = mapped_column(Timestamp, default=utcnow)
    retired_at: Mapped[datetime | None] = mapped_column(Timestamp)
    retire_reason: Mapped[str] = mapped_column(String(200), default="")
    zone: Mapped[Zone | None] = relationship()


item_tags = Table(
    "item_tags",
    Base.metadata,
    Column("item_id", ForeignKey("items.id", ondelete="CASCADE"), primary_key=True),
    Column("tag_id", ForeignKey("tags.id", ondelete="CASCADE"), primary_key=True),
)


class Tag(Base):
    __tablename__ = "tags"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(40), unique=True)
    color: Mapped[str] = mapped_column(String(9), default="#869397")


class Item(Base):
    __tablename__ = "items"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    category: Mapped[str] = mapped_column(String(80), default="")
    qty: Mapped[int] = mapped_column(Integer, default=1)
    notes: Mapped[str] = mapped_column(Text, default="")
    bin_id: Mapped[int | None] = mapped_column(ForeignKey("bins.id", ondelete="RESTRICT"), index=True)
    photo: Mapped[str | None] = mapped_column(String(80))
    status: Mapped[str] = mapped_column(String(10), default="active")
    created_at: Mapped[datetime] = mapped_column(Timestamp, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(Timestamp, default=utcnow, onupdate=utcnow)
    retired_at: Mapped[datetime | None] = mapped_column(Timestamp)
    retire_reason: Mapped[str] = mapped_column(String(200), default="")
    # Value & warranty (all optional). purchase_price is per unit; value = price × qty.
    purchase_price: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    purchase_date: Mapped[date | None] = mapped_column(Date)
    vendor: Mapped[str] = mapped_column(String(120), default="", server_default="")
    manufacturer: Mapped[str] = mapped_column(String(120), default="", server_default="")
    model: Mapped[str] = mapped_column(String(120), default="", server_default="")
    serial: Mapped[str] = mapped_column(String(120), default="", server_default="")
    warranty_expires: Mapped[date | None] = mapped_column(Date, index=True)
    insured: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))
    sold_price: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    sold_to: Mapped[str] = mapped_column(String(120), default="", server_default="")
    # Values for admin-defined fields, keyed by FieldDef.id (as a string).
    custom_fields: Mapped[dict] = mapped_column(JsonType, default=dict, server_default=text("'{}'"))
    bin: Mapped[Bin | None] = relationship()
    tags: Mapped[list[Tag]] = relationship(secondary=item_tags, order_by="Tag.name")
    open_checkout: Mapped["Checkout | None"] = relationship(
        primaryjoin="and_(Checkout.item_id == Item.id, Checkout.in_at.is_(None))",
        viewonly=True,
        uselist=False,
    )


class Attachment(Base):
    """A photo or document on an item. The item's cover photo is `Item.photo` (one of these files)."""

    __tablename__ = "attachments"
    id: Mapped[int] = mapped_column(primary_key=True)
    item_id: Mapped[int] = mapped_column(ForeignKey("items.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(10))  # photo | document
    file: Mapped[str] = mapped_column(String(80), unique=True)
    original_name: Mapped[str] = mapped_column(String(200), default="")
    mime: Mapped[str] = mapped_column(String(60))
    size: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(Timestamp, default=utcnow)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))


class FieldDef(Base):
    """An admin-defined item field, e.g. "Voltage" (number) or "Manual link" (link)."""

    __tablename__ = "field_defs"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(60), unique=True)
    type: Mapped[str] = mapped_column(String(10))  # text | number | date | yes_no | link
    position: Mapped[int] = mapped_column(Integer, default=0)
    archived: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))
    created_at: Mapped[datetime] = mapped_column(Timestamp, default=utcnow)


class Checkout(Base):
    __tablename__ = "checkouts"
    __table_args__ = (
        Index(
            "one_open_checkout_per_item",
            "item_id",
            unique=True,
            postgresql_where=text("in_at IS NULL"),
            sqlite_where=text("in_at IS NULL"),
        ),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    item_id: Mapped[int] = mapped_column(ForeignKey("items.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    out_at: Mapped[datetime] = mapped_column(Timestamp, default=utcnow)
    due_at: Mapped[datetime | None] = mapped_column(Timestamp)
    in_at: Mapped[datetime | None] = mapped_column(Timestamp)
    note: Mapped[str] = mapped_column(String(300), default="")
    user: Mapped[User | None] = relationship()


class Event(Base):
    __tablename__ = "events"
    id: Mapped[int] = mapped_column(primary_key=True)
    at: Mapped[datetime] = mapped_column(Timestamp, default=utcnow, index=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    entity: Mapped[str] = mapped_column(String(16))
    entity_id: Mapped[int] = mapped_column()
    action: Mapped[str] = mapped_column(String(24))
    payload: Mapped[dict] = mapped_column(JsonType, default=dict)
    delivered_at: Mapped[datetime | None] = mapped_column(Timestamp)
    attempts: Mapped[int] = mapped_column(default=0)
    next_attempt_at: Mapped[datetime | None] = mapped_column(Timestamp)
    last_error: Mapped[str] = mapped_column(String(300), default="")


class ReminderSent(Base):
    """One row per reminder delivered to one recipient, so reruns never repeat a reminder."""

    __tablename__ = "reminders_sent"
    __table_args__ = (UniqueConstraint("key", "recipient"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    key: Mapped[str] = mapped_column(String(80))  # e.g. "warranty_soon:12:2027-01-31"
    recipient: Mapped[str] = mapped_column(String(40))  # "user:<id>" or "webhook"
    sent_at: Mapped[datetime] = mapped_column(Timestamp, default=utcnow, index=True)


class AppSetting(Base):
    __tablename__ = "app_settings"
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[dict] = mapped_column(JsonType, default=dict)
