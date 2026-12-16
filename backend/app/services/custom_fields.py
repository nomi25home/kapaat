import math
from datetime import date
from typing import Any
from urllib.parse import urlparse

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session, object_session

from ..models import FieldDef, Item

FIELD_TYPES = ("text", "number", "date", "yes_no", "link")
MAX_TEXT = 500


def _bad(name: str, why: str) -> HTTPException:
    return HTTPException(422, f"{name}: {why}")


def coerce(field: FieldDef, value: Any) -> Any:
    """Validate one value for its field type. Returns None for 'clear this field'."""
    if value is None or value == "":
        return None
    if field.type == "text":
        if not isinstance(value, str):
            raise _bad(field.name, "must be text")
        if len(value) > MAX_TEXT:
            raise _bad(field.name, f"at most {MAX_TEXT} characters")
        return value.strip() or None
    if field.type == "number":
        if isinstance(value, bool) or not isinstance(value, int | float | str):
            raise _bad(field.name, "must be a number")
        try:
            number = float(value)
        except ValueError as exc:
            raise _bad(field.name, "must be a number") from exc
        if not math.isfinite(number):
            raise _bad(field.name, "must be a number")
        return int(number) if number.is_integer() else number
    if field.type == "date":
        try:
            return date.fromisoformat(str(value)).isoformat()
        except ValueError as exc:
            raise _bad(field.name, "must be a date like 2026-12-31") from exc
    if field.type == "yes_no":
        if not isinstance(value, bool):
            raise _bad(field.name, "must be true or false")
        return value
    if field.type == "link":
        url = str(value).strip()
        if len(url) > MAX_TEXT or urlparse(url).scheme not in {"http", "https"} or not urlparse(url).netloc:
            raise _bad(field.name, "must be a link starting with http:// or https://")
        return url
    raise _bad(field.name, "has an unknown type")


def merge(db: Session, current: dict, updates: dict[str, Any]) -> dict:
    """Apply updates (field id → value, None clears) on top of current values."""
    if not updates:
        return dict(current)
    ids = []
    for key in updates:
        if not str(key).isdigit():
            raise HTTPException(422, f"Unknown custom field {key!r}")
        ids.append(int(key))
    fields = {f.id: f for f in db.scalars(select(FieldDef).where(FieldDef.id.in_(ids)))}
    result = dict(current)
    for key, value in updates.items():
        field = fields.get(int(key))
        if not field:
            raise HTTPException(422, f"Unknown custom field {key!r}")
        clean = coerce(field, value)
        if clean is None:
            result.pop(str(field.id), None)
        elif field.archived and result.get(str(field.id)) != clean:
            raise _bad(field.name, "is archived; restore it to change values")
        else:
            result[str(field.id)] = clean
    return result


def field_names(db: Session) -> dict[str, str]:
    """Field id (str) → name, cached for the life of the DB session."""
    cache = db.info.get("field_names")
    if cache is None:
        cache = {str(f.id): f.name for f in db.scalars(select(FieldDef))}
        db.info["field_names"] = cache
    return cache


def by_name(item: Item) -> dict[str, Any]:
    """An item's custom values keyed by field name, for exports and webhook consumers."""
    if not item.custom_fields:
        return {}
    db = object_session(item)
    names = field_names(db) if db else {}
    return {names.get(k, k): v for k, v in item.custom_fields.items()}
