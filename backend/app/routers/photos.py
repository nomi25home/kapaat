import io
import re
import uuid
from pathlib import Path

from fastapi import APIRouter, HTTPException, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse
from PIL import Image, ImageOps, UnidentifiedImageError
from sqlalchemy import select

from ..config import get_settings
from ..deps import AdminUser, CurrentUser, Db
from ..models import Attachment
from ..services import vision
from ..services.events import record
from ..services.queries import active_bin, get_item

router = APIRouter(prefix="/api", tags=["photos"])

MAX_SIDE = 1600
NAME_RE = re.compile(r"^[0-9a-f]{32}\.jpg$")
Image.MAX_IMAGE_PIXELS = 60_000_000


def photos_dir() -> Path:
    path = Path(get_settings().photos_dir)
    path.mkdir(parents=True, exist_ok=True)
    return path


async def _read(file: UploadFile) -> bytes:
    limit = get_settings().max_upload_mb * 1024 * 1024
    data = await file.read(limit + 1)
    if len(data) > limit:
        raise HTTPException(413, f"Photo is larger than {get_settings().max_upload_mb} MB")
    return data


async def _store(file: UploadFile) -> str:
    return save_image_bytes(await _read(file))


def save_image_bytes(data: bytes) -> str:
    try:
        img = Image.open(io.BytesIO(data))
        img.verify()
        img = Image.open(io.BytesIO(data))
        if img.format not in {"JPEG", "PNG", "WEBP", "GIF", "MPO"}:
            raise HTTPException(400, "Upload a JPEG, PNG, WebP or GIF image")
        # Re-encode: normalises orientation, strips EXIF/GPS, bounds size.
        img = ImageOps.exif_transpose(img).convert("RGB")
        img.thumbnail((MAX_SIDE, MAX_SIDE))
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as exc:
        raise HTTPException(400, "That file is not a readable image") from exc
    name = f"{uuid.uuid4().hex}.jpg"
    img.save(photos_dir() / name, "JPEG", quality=85, optimize=True)
    return name


def _remove(name: str | None) -> None:
    if name and NAME_RE.match(name):
        (photos_dir() / name).unlink(missing_ok=True)


@router.post("/items/detect-photo")
async def detect_photo(file: UploadFile, db: Db, admin: AdminUser) -> dict:
    """Admins only: every call is billed to the provider account the admin configured."""
    cfg = vision.load_config(db)
    if not cfg.active:
        raise HTTPException(503, "AI from photo isn't set up")
    data = await _read(file)
    try:
        # The model call is blocking and can take a while; keep it off the event loop.
        return await run_in_threadpool(vision.detect_item, data, cfg)
    except vision.VisionError as exc:
        raise HTTPException(502, f"Couldn't detect item details: {exc.summary()}") from exc


@router.post("/items/{item_id}/photo")
async def upload_item_photo(item_id: int, file: UploadFile, db: Db, user: CurrentUser) -> dict:
    """Adds a photo and makes it the cover. Earlier photos stay in the item's attachments."""
    item = get_item(db, item_id)
    data = await _read(file)
    name = save_image_bytes(data)
    db.add(
        Attachment(
            item_id=item.id, kind="photo", file=name, original_name=file.filename or "photo.jpg",
            mime="image/jpeg", size=len(data), user_id=user.id,
        )
    )  # fmt: skip
    item.photo = name
    record(db, user, "item", item.id, "photo_updated", {})
    db.commit()
    return {"photo": name}


@router.delete("/items/{item_id}/photo", status_code=204)
def delete_item_photo(item_id: int, db: Db, user: CurrentUser) -> None:
    """Removes the cover photo; the next photo, if any, becomes the cover."""
    item = get_item(db, item_id)
    cover = db.scalar(select(Attachment).where(Attachment.item_id == item.id, Attachment.file == item.photo))
    old = item.photo
    item.photo = db.scalar(
        select(Attachment.file)
        .where(Attachment.item_id == item.id, Attachment.kind == "photo", Attachment.file != old)
        .order_by(Attachment.id)
        .limit(1)
    )
    if cover:
        db.delete(cover)
    db.commit()
    _remove(old)


@router.post("/bins/{bin_id}/photo")
async def upload_bin_photo(bin_id: int, file: UploadFile, db: Db, user: CurrentUser) -> dict:
    b = active_bin(db, bin_id)
    name = await _store(file)
    old, b.photo = b.photo, name
    record(db, user, "bin", b.id, "photo_updated", {})
    db.commit()
    _remove(old)
    return {"photo": name}


@router.delete("/bins/{bin_id}/photo", status_code=204)
def delete_bin_photo(bin_id: int, db: Db, user: CurrentUser) -> None:
    b = active_bin(db, bin_id)
    old, b.photo = b.photo, None
    db.commit()
    _remove(old)


@router.get("/photos/{name}")
def get_photo(name: str, user: CurrentUser) -> FileResponse:
    if not NAME_RE.match(name):
        raise HTTPException(404, "Photo not found")
    path = photos_dir() / name
    if not path.is_file():
        raise HTTPException(404, "Photo not found")
    return FileResponse(path, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=31536000"})
