import io
import os

from alembic.config import Config
from PIL import Image
from sqlalchemy import text

from alembic import command
from app.db import get_engine
from app.routers.photos import photos_dir

PDF = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n"


def png(color=(10, 120, 200)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (30, 20), color).save(buf, "PNG")
    return buf.getvalue()


def item(api, **kw):
    return api.post("/api/items", json={"name": "Router", **kw}).json()


def upload(api, item_id, *files):
    return api.post(f"/api/items/{item_id}/attachments", files=[("files", f) for f in files])


def test_upload_photos_and_pdf(admin):
    i = item(admin)
    r = upload(admin, i["id"], ("front.png", png(), "image/png"), ("manual.pdf", PDF, "application/pdf"))
    assert r.status_code == 201, r.text
    photo, doc = r.json()
    assert (photo["kind"], photo["mime"], photo["is_cover"]) == ("photo", "image/jpeg", True)
    assert (doc["kind"], doc["original_name"], doc["is_cover"]) == ("document", "manual.pdf", False)
    assert admin.get(f"/api/items/{i['id']}").json()["photo"]  # first photo became the cover
    assert len(admin.get(f"/api/items/{i['id']}/attachments").json()) == 2

    got = admin.get(doc["url"])
    assert got.status_code == 200 and got.content == PDF
    assert got.headers["content-disposition"].startswith("attachment")
    assert got.headers["x-content-type-options"] == "nosniff"
    img = admin.get(photo["url"])
    assert img.status_code == 200 and img.content[:2] == b"\xff\xd8"


def test_rejects_non_images_and_fake_pdfs(admin):
    i = item(admin)
    for name, data, mime in [
        ("page.html", b"<html><script>alert(1)</script></html>", "text/html"),
        ("fake.pdf", b"PDF but not really", "application/pdf"),
        ("evil.png", b"%PDX-not-a-pdf", "image/png"),
    ]:
        r = upload(admin, i["id"], (name, data, mime))
        assert r.status_code == 400, (name, r.text)
    assert admin.get(f"/api/items/{i['id']}/attachments").json() == []


def test_failed_batch_leaves_no_files(admin):
    i = item(admin)
    before = set(os.listdir(photos_dir()))
    r = upload(admin, i["id"], ("ok.png", png(), "image/png"), ("bad.txt", b"hello", "text/plain"))
    assert r.status_code == 400
    assert set(os.listdir(photos_dir())) == before
    assert admin.get(f"/api/items/{i['id']}").json()["photo"] is None


def test_oversize_rejected(admin, monkeypatch):
    from app.config import get_settings

    monkeypatch.setattr(get_settings(), "max_upload_mb", 0)
    i = item(admin)
    assert upload(admin, i["id"], ("x.pdf", PDF, "application/pdf")).status_code == 413


def test_attachments_require_sign_in(admin, anon):
    i = item(admin)
    doc = upload(admin, i["id"], ("m.pdf", PDF, "application/pdf")).json()[0]
    assert anon.get(doc["url"]).status_code == 401
    assert anon.get(f"/api/items/{i['id']}/attachments").status_code == 401


def test_cover_switch_and_delete(admin):
    i = item(admin)
    first, second = upload(
        admin, i["id"], ("a.png", png(), "image/png"), ("b.png", png((1, 2, 3)), "image/png")
    ).json()
    doc = upload(admin, i["id"], ("m.pdf", PDF, "application/pdf")).json()[0]
    assert admin.post(f"/api/attachments/{doc['id']}/cover").status_code == 422
    r = admin.post(f"/api/attachments/{second['id']}/cover")
    assert r.json()["is_cover"] is True
    cover_file = admin.get(f"/api/items/{i['id']}").json()["photo"]

    # Deleting the cover promotes the next photo; deleting the last photo clears it.
    assert admin.delete(f"/api/attachments/{second['id']}").status_code == 204
    assert not (photos_dir() / cover_file).exists()
    assert admin.get(f"/api/items/{i['id']}").json()["photo"] is not None
    assert admin.delete(f"/api/attachments/{first['id']}").status_code == 204
    assert admin.get(f"/api/items/{i['id']}").json()["photo"] is None
    kinds = [a["kind"] for a in admin.get(f"/api/items/{i['id']}/attachments").json()]
    assert kinds == ["document"]
    actions = [e["action"] for e in admin.get(f"/api/items/{i['id']}/history").json()]
    assert actions.count("attachment_removed") == 2 and actions.count("attachment_added") == 3


def test_legacy_photo_endpoint_keeps_earlier_photos(admin):
    i = item(admin)
    admin.post(f"/api/items/{i['id']}/photo", files={"file": ("a.png", png(), "image/png")})
    admin.post(f"/api/items/{i['id']}/photo", files={"file": ("b.png", png((9, 9, 9)), "image/png")})
    atts = admin.get(f"/api/items/{i['id']}/attachments").json()
    assert len(atts) == 2 and atts[1]["is_cover"] and not atts[0]["is_cover"]
    assert admin.delete(f"/api/items/{i['id']}/photo").status_code == 204
    atts = admin.get(f"/api/items/{i['id']}/attachments").json()
    assert len(atts) == 1 and atts[0]["is_cover"]


def test_filename_is_sanitised(admin):
    i = item(admin)
    doc = upload(admin, i["id"], ('../../etc/"pass\nwd".pdf', PDF, "application/pdf")).json()[0]
    assert (
        "/" not in doc["original_name"]
        and '"' not in doc["original_name"]
        and "\n" not in doc["original_name"]
    )


def test_migration_turns_cover_photos_into_attachments(admin):
    i = item(admin)
    (photos_dir() / ("a" * 32 + ".jpg")).write_bytes(b"x" * 7)
    cfg = Config(os.path.join(os.path.dirname(__file__), "..", "alembic.ini"))
    cfg.set_main_option("script_location", os.path.join(os.path.dirname(__file__), "..", "alembic"))
    os.environ["PHOTOS_DIR"] = str(photos_dir())
    try:
        command.downgrade(cfg, "0002")
        with get_engine().begin() as conn:
            conn.execute(
                text("UPDATE items SET photo = :p WHERE id = :id"), {"p": "a" * 32 + ".jpg", "id": i["id"]}
            )
        command.upgrade(cfg, "head")
    finally:
        command.upgrade(cfg, "head")
    atts = admin.get(f"/api/items/{i['id']}/attachments").json()
    assert len(atts) == 1 and atts[0]["is_cover"] and atts[0]["size"] == 7 and atts[0]["kind"] == "photo"
