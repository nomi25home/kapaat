from fastapi import APIRouter, HTTPException
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from ..deps import AdminUser, CurrentUser, Db
from ..models import FieldDef
from ..schemas import FieldDefIn, FieldDefOut, FieldDefUpdate

router = APIRouter(prefix="/api/fields", tags=["custom fields"])

MAX_FIELDS = 50


def _commit(db: Db) -> None:
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, "A field with that name already exists") from exc
    db.info.pop("field_names", None)


@router.get("", response_model=list[FieldDefOut])
def list_fields(db: Db, user: CurrentUser) -> list[FieldDef]:
    return list(db.scalars(select(FieldDef).order_by(FieldDef.position, FieldDef.id)))


@router.post("", response_model=FieldDefOut, status_code=201)
def create_field(body: FieldDefIn, db: Db, admin: AdminUser) -> FieldDef:
    if db.scalar(select(func.count(FieldDef.id))) >= MAX_FIELDS:
        raise HTTPException(409, f"At most {MAX_FIELDS} custom fields")
    last = db.scalar(select(func.max(FieldDef.position))) or 0
    field = FieldDef(name=body.name.strip(), type=body.type, position=last + 1)
    db.add(field)
    _commit(db)
    return field


@router.patch("/{field_id}", response_model=FieldDefOut)
def update_field(field_id: int, body: FieldDefUpdate, db: Db, admin: AdminUser) -> FieldDef:
    field = db.get(FieldDef, field_id)
    if not field:
        raise HTTPException(404, "Field not found")
    if body.name is not None:
        field.name = body.name.strip()
    if body.position is not None:
        field.position = body.position
    if body.archived is not None:
        field.archived = body.archived
    _commit(db)
    return field
