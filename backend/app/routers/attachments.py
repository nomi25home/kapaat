import re
import unicodedata
import uuid

from fastapi import APIRouter, HTTPException, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy import func, select

from ..config import get_settings
from ..deps import CurrentUser, Db
from ..models import Attachment, Item
from ..schemas import AttachmentOut
from ..services.events import record
from ..services.queries import get_item
from .photos import photos_dir, save_image_bytes

router = APIRouter(prefix="/api", tags=["attachments"])

MAX_PER_ITEM = 50
FILE_RE = re.compile(r"^[0-9a-f]{32}\.(jpg|pdf)$")


def _out(a: Attachment, cover: str | None) -> AttachmentOut:
    return AttachmentOut(
        id=a.id,
        item_id=a.item_id,
        kind=a.kind,
        original_name=a.original_name,
        mime=a.mime,
        size=a.size,
        created_at=a.created_at,
        is_cover=a.file == cover,
        url=f"/api/attachments/{a.id}",
    )


def _clean_name(name: str | None, fallback: str) -> str:
    name = unicodedata.normalize("NFKC", (name or "").rsplit("/", 1)[-1].rsplit("\\", 1)[-1])
    name = "".join(c for c in name if c.isprintable() and c not in '"\\;')
    return name.strip()[:200] or fallback


def _store(data: bytes, filename: str | None) -> tuple[str, str, str, str]:
    """Returns (kind, stored file, mime, original name). PDFs are kept as-is; images are re-encoded."""
    if data.startswith(b"%PDF-"):
        stored = f"{uuid.uuid4().hex}.pdf"
        (photos_dir() / stored).write_bytes(data)
        return "document", stored, "application/pdf", _clean_name(filename, "document.pdf")
    try:
        stored = save_image_bytes(data)
    except HTTPException as exc:
        raise HTTPException(
            400, f"{filename or 'That file'}: upload photos (JPEG, PNG, WebP, GIF) or PDF documents"
        ) from exc
    return "photo", stored, "image/jpeg", _clean_name(filename, "photo.jpg")


def _remove_file(name: str) -> None:
    if FILE_RE.match(name):
        (photos_dir() / name).unlink(missing_ok=True)


def _attachment(db: Db, attachment_id: int) -> Attachment:
    a = db.get(Attachment, attachment_id)
    if not a:
        raise HTTPException(404, "Attachment not found")
    return a


@router.get("/items/{item_id}/attachments", response_model=list[AttachmentOut])
def list_attachments(item_id: int, db: Db, user: CurrentUser) -> list[AttachmentOut]:
    item = get_item(db, item_id)
    rows = db.scalars(select(Attachment).where(Attachment.item_id == item_id).order_by(Attachment.id))
    return [_out(a, item.photo) for a in rows]


@router.post("/items/{item_id}/attachments", response_model=list[AttachmentOut], status_code=201)
async def upload_attachments(
    item_id: int, files: list[UploadFile], db: Db, user: CurrentUser
) -> list[AttachmentOut]:
    item = get_item(db, item_id)
    existing = db.scalar(select(func.count(Attachment.id)).where(Attachment.item_id == item_id))
    if existing + len(files) > MAX_PER_ITEM:
        raise HTTPException(409, f"An item can have at most {MAX_PER_ITEM} photos and documents")
    limit = get_settings().max_upload_mb * 1024 * 1024
    stored: list[str] = []
    created: list[Attachment] = []
    try:
        for f in files:
            data = await f.read(limit + 1)
            if len(data) > limit:
                raise HTTPException(
                    413, f"{f.filename or 'A file'} is larger than {get_settings().max_upload_mb} MB"
                )
            kind, name, mime, original = _store(data, f.filename)
            stored.append(name)
            a = Attachment(
                item_id=item.id,
                kind=kind,
                file=name,
                original_name=original,
                mime=mime,
                size=len(data),
                user_id=user.id,
            )
            db.add(a)
            created.append(a)
            if kind == "photo" and not item.photo:
                item.photo = name
        db.flush()
        for a in created:
            record(db, user, "item", item.id, "attachment_added", {"kind": a.kind, "name": a.original_name})
        db.commit()
    except Exception:
        db.rollback()
        for name in stored:  # nothing half-uploaded is left on disk
            _remove_file(name)
        raise
    return [_out(a, item.photo) for a in created]


@router.get("/attachments/{attachment_id}")
def get_attachment(attachment_id: int, db: Db, user: CurrentUser) -> FileResponse:
    a = _attachment(db, attachment_id)
    path = photos_dir() / a.file
    if not FILE_RE.match(a.file) or not path.is_file():
        raise HTTPException(404, "File not found")
    headers = {"Cache-Control": "private, max-age=31536000", "X-Content-Type-Options": "nosniff"}
    if a.kind == "document":
        # Always download documents rather than render them inside the app's origin.
        return FileResponse(path, media_type=a.mime, filename=a.original_name, headers=headers)
    return FileResponse(path, media_type=a.mime, headers=headers)


@router.post("/attachments/{attachment_id}/cover", response_model=AttachmentOut)
def set_cover(attachment_id: int, db: Db, user: CurrentUser) -> AttachmentOut:
    a = _attachment(db, attachment_id)
    if a.kind != "photo":
        raise HTTPException(422, "Only a photo can be the cover")
    item = db.get(Item, a.item_id)
    item.photo = a.file
    record(db, user, "item", item.id, "photo_updated", {})
    db.commit()
    return _out(a, item.photo)


@router.delete("/attachments/{attachment_id}", status_code=204)
def delete_attachment(attachment_id: int, db: Db, user: CurrentUser) -> None:
    a = _attachment(db, attachment_id)
    item = db.get(Item, a.item_id)
    if item.photo == a.file:
        item.photo = db.scalar(
            select(Attachment.file)
            .where(Attachment.item_id == item.id, Attachment.kind == "photo", Attachment.id != a.id)
            .order_by(Attachment.id)
            .limit(1)
        )
    record(db, user, "item", item.id, "attachment_removed", {"kind": a.kind, "name": a.original_name})
    name = a.file
    db.delete(a)
    db.commit()
    _remove_file(name)
