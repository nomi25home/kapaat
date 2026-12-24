"""Settings → AI from photo: precedence, key masking, test connection, model list, Add Item gating."""

import io
import json
import logging

import httpx
import pytest
from PIL import Image
from sqlalchemy import select

from app.config import get_settings
from app.db import session_factory
from app.models import AppSetting, Event
from app.services import vision

KEY = "sk-live-abcdefghijklmnop1234"
GOOD = (
    '{"name": "Espresso cup", "category": "Kitchen", "notes": "A cup on a saucer", "tags": ["cup", "coffee"]}'
)


@pytest.fixture(autouse=True)
def no_env_vision(monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "vision_api_base", "")
    monkeypatch.setattr(s, "vision_api_key", "")
    monkeypatch.setattr(s, "vision_model", "")
    monkeypatch.setattr(vision.time, "sleep", lambda _: None)
    return s


@pytest.fixture
def provider(monkeypatch):
    """A fake OpenAI-compatible server. Set .status/.content to change how it answers."""

    class Fake:
        status = 200
        content = GOOD
        calls: list = []

        def post(self, url, **kwargs):
            self.calls.append({"url": url, **kwargs})
            req = httpx.Request("POST", url)
            if self.status != 200:
                return httpx.Response(self.status, json={"error": {"message": f"nope {KEY}"}}, request=req)
            return httpx.Response(
                200, json={"choices": [{"message": {"content": self.content}}]}, request=req
            )

        def get(self, url, **kwargs):
            self.calls.append({"url": url, **kwargs})
            req = httpx.Request("GET", url)
            if self.status != 200:
                return httpx.Response(self.status, json={"error": {"message": "nope"}}, request=req)
            return httpx.Response(200, json={"data": [{"id": "gpt-4o-mini"}, {"id": "gpt-4o"}]}, request=req)

    fake = Fake()
    fake.calls = []
    monkeypatch.setattr(httpx, "post", fake.post)
    monkeypatch.setattr(httpx, "get", fake.get)
    return fake


def openai_form(**kw) -> dict:
    return {
        "provider": "openai",
        "base_url": "https://api.openai.com/v1",
        "model": "gpt-4o-mini",
        "api_key": KEY,
        "enabled": True,
        **kw,
    }


def jpeg() -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (8, 8), "blue").save(buf, "JPEG")
    return buf.getvalue()


def detect(api):
    return api.post("/api/items/detect-photo", files={"file": ("p.jpg", jpeg(), "image/jpeg")})


# --- defaults and precedence -------------------------------------------------------------


def test_fresh_install_is_off(admin):
    body = admin.get("/api/settings/vision").json()
    assert body["enabled"] is False and body["active"] is False and body["source"] == "none"
    assert [p["id"] for p in body["presets"]] == [
        "openai",
        "openrouter",
        "gemini",
        "ollama",
        "lmstudio",
        "custom",
    ]
    assert admin.get("/api/auth/features").json()["vision"] is False
    assert detect(admin).status_code == 503


def test_env_config_keeps_working_with_model_auto(admin, no_env_vision, provider):
    # An existing deployment: only VISION_API_BASE and VISION_API_KEY in .env, no VISION_MODEL.
    no_env_vision.vision_api_base = "https://router.test/v1"
    no_env_vision.vision_api_key = KEY
    body = admin.get("/api/settings/vision").json()
    assert (body["source"], body["enabled"], body["model"], body["key_set"]) == ("env", True, "auto", True)
    assert admin.get("/api/auth/features").json()["vision"] is True
    r = detect(admin)
    assert r.status_code == 200 and r.json()["name"] == "Espresso cup"
    assert provider.calls[-1]["json"]["model"] == "auto"
    assert provider.calls[-1]["headers"]["Authorization"] == f"Bearer {KEY}"


def test_keyless_env_config_works(admin, no_env_vision, provider):
    no_env_vision.vision_api_base = "http://ollama:11434/v1"
    no_env_vision.vision_model = "qwen2.5vl:7b"
    assert detect(admin).status_code == 200
    assert "Authorization" not in provider.calls[-1]["headers"]


def test_saved_settings_override_env(admin, no_env_vision, provider):
    no_env_vision.vision_api_base = "https://router.test/v1"
    no_env_vision.vision_api_key = KEY
    r = admin.put("/api/settings/vision", json=openai_form(enabled=False))
    assert r.status_code == 200 and r.json()["source"] == "settings"
    # Saved-and-off wins over the env config that would otherwise turn it on.
    assert admin.get("/api/auth/features").json()["vision"] is False
    assert detect(admin).status_code == 503
    admin.put("/api/settings/vision", json=openai_form(api_key=""))
    assert detect(admin).status_code == 200
    assert provider.calls[-1]["url"] == "https://api.openai.com/v1/chat/completions"


# --- the key ---------------------------------------------------------------------------------


def test_key_is_masked_kept_when_blank_and_removable(admin):
    r = admin.put("/api/settings/vision", json=openai_form())
    assert r.status_code == 200
    body = r.json()
    assert KEY not in json.dumps(body)
    assert (body["key_set"], body["key_hint"]) == (True, "…1234")
    assert "api_key" not in body

    # Saving with the key field blank keeps the stored key.
    body = admin.put("/api/settings/vision", json=openai_form(api_key="", model="gpt-4o")).json()
    assert (body["key_set"], body["model"]) == (True, "gpt-4o")
    body = admin.put("/api/settings/vision", json=openai_form(api_key=None, enabled=False)).json()
    assert body["key_set"] is True

    # Remove key.
    body = admin.put(
        "/api/settings/vision", json=openai_form(api_key="", clear_key=True, enabled=False)
    ).json()
    assert (body["key_set"], body["key_hint"]) == (False, "")
    with session_factory()() as db:
        assert db.get(AppSetting, "vision").value["api_key_sealed"] == ""


def test_short_keys_get_no_hint(admin):
    body = admin.put("/api/settings/vision", json=openai_form(api_key="abc123")).json()
    assert (body["key_set"], body["key_hint"]) == (True, "")


def test_stored_key_is_not_sent_to_a_different_server(admin, provider):
    admin.put("/api/settings/vision", json=openai_form())
    form = {"provider": "custom", "base_url": "https://elsewhere.test/v1", "model": "m", "enabled": False}
    admin.post("/api/settings/vision/test", json=form)
    assert "Authorization" not in provider.calls[-1]["headers"]
    # ...and moving the saved config to another server drops the old key.
    body = admin.put("/api/settings/vision", json=form).json()
    assert body["key_set"] is False


def test_key_never_appears_in_any_response_event_or_log(admin, provider, caplog):
    caplog.set_level(logging.DEBUG)
    admin.put("/api/settings/vision", json=openai_form())
    form = openai_form(api_key="")
    responses = [
        admin.get("/api/settings/vision"),
        admin.post("/api/settings/vision/test", json=form),
        admin.post("/api/settings/vision/models", json=form),
        admin.get("/api/auth/features"),
        admin.get("/api/auth/me"),
        detect(admin),
    ]
    provider.status = 401  # the fake echoes the key in its error message
    responses += [admin.post("/api/settings/vision/test", json=form), detect(admin)]
    for r in responses:
        assert KEY not in r.text, r.request.url
    with session_factory()() as db:
        events = db.scalars(select(Event)).all()
        assert all("vision" not in f"{e.entity}.{e.action}" for e in events)
        assert KEY not in json.dumps([e.payload for e in events])
    assert KEY not in caplog.text


def test_key_is_encrypted_at_rest(admin):
    admin.put("/api/settings/vision", json=openai_form())
    with session_factory()() as db:
        stored = db.get(AppSetting, "vision").value
    assert KEY not in json.dumps(stored)
    assert "api_key" not in stored
    assert stored["api_key_sealed"].startswith("enc:v1:")
    with session_factory()() as db:
        cfg = vision.load_config(db)
    assert cfg.api_key == KEY
    assert KEY not in repr(cfg)


def test_changed_secret_key_means_reenter_the_key(admin, provider, monkeypatch):
    admin.put("/api/settings/vision", json=openai_form())
    monkeypatch.setattr(get_settings(), "secret_key", "a-completely-different-secret-key-0123456789")
    body = admin.get("/api/settings/vision").json()
    assert (body["key_set"], body["key_unreadable"]) == (False, True)
    # Nothing undecryptable is sent anywhere.
    admin.post("/api/settings/vision/test", json=openai_form(api_key=""))
    assert "Authorization" not in provider.calls[-1]["headers"]
    # Entering the key again fixes it.
    body = admin.put("/api/settings/vision", json=openai_form()).json()
    assert (body["key_set"], body["key_unreadable"]) == (True, False)


# --- validation and access ----------------------------------------------------------------------


@pytest.mark.parametrize(
    ("form", "detail"),
    [
        (openai_form(base_url="ftp://x/v1"), "http://"),
        (openai_form(model=""), "base URL and a model"),
        (openai_form(base_url=""), "base URL and a model"),
        (openai_form(api_key=""), "OpenAI needs an API key"),
    ],
)
def test_enable_validation(admin, form, detail):
    r = admin.put("/api/settings/vision", json=form)
    assert r.status_code == 422 and detail in r.json()["detail"]


def test_local_presets_need_no_key(admin):
    form = {
        "provider": "ollama",
        "base_url": "http://host.docker.internal:11434/v1",
        "model": "qwen2.5vl:7b",
        "enabled": True,
    }
    r = admin.put("/api/settings/vision", json=form)
    assert r.status_code == 200 and r.json()["active"] is True


def test_disabled_config_can_be_saved_incomplete(admin):
    r = admin.put(
        "/api/settings/vision", json={"provider": "custom", "base_url": "", "model": "", "enabled": False}
    )
    assert r.status_code == 200


def test_vision_settings_are_admin_only(member):
    assert member.get("/api/settings/vision").status_code == 403
    assert member.put("/api/settings/vision", json=openai_form()).status_code == 403
    assert member.post("/api/settings/vision/test", json=openai_form()).status_code == 403
    assert member.post("/api/settings/vision/models", json=openai_form()).status_code == 403


# --- test connection -------------------------------------------------------------------------


def test_connection_success_uses_unsaved_values_and_bundled_sample(admin, provider):
    r = admin.post("/api/settings/vision/test", json=openai_form(enabled=False))
    body = r.json()
    assert r.status_code == 200 and body["ok"] is True
    assert body["result"]["name"] == "Espresso cup" and body["result"]["tags"] == ["cup", "coffee"]
    assert body["model"] == "gpt-4o-mini" and isinstance(body["elapsed_ms"], int)
    image_url = provider.calls[-1]["json"]["messages"][0]["content"][1]["image_url"]["url"]
    assert image_url.startswith("data:image/jpeg;base64,")
    # Nothing was saved.
    assert admin.get("/api/settings/vision").json()["source"] == "none"


@pytest.mark.parametrize(
    ("status", "hint"),
    [(401, "key was rejected"), (404, "Wrong base URL or model name")],
)
def test_connection_failure_shape(admin, provider, status, hint):
    provider.status = status
    body = admin.post("/api/settings/vision/test", json=openai_form()).json()
    assert body["ok"] is False and body["status"] == status
    assert body["message"].startswith("nope") and "[redacted]" in body["message"]
    assert hint in body["hint"]
    assert "result" not in body


def test_connection_refused_shape(admin, monkeypatch):
    def refuse(url, **kwargs):
        raise httpx.ConnectError("[Errno 111] Connection refused", request=httpx.Request("POST", url))

    monkeypatch.setattr(httpx, "post", refuse)
    form = {"provider": "ollama", "base_url": "http://localhost:11434/v1", "model": "qwen2.5vl:7b"}
    body = admin.post("/api/settings/vision/test", json=form).json()
    assert body["ok"] is False and body["status"] is None
    assert "Couldn't connect to localhost" in body["message"]
    assert "host.docker.internal" in body["hint"]


def test_connection_with_fenced_json_and_no_json_mode(admin, monkeypatch):
    def picky(url, **kwargs):
        req = httpx.Request("POST", url)
        if "response_format" in kwargs["json"]:
            return httpx.Response(400, json={"error": "response_format not supported"}, request=req)
        content = f"```json\n{GOOD}\n```"
        return httpx.Response(200, json={"choices": [{"message": {"content": content}}]}, request=req)

    monkeypatch.setattr(httpx, "post", picky)
    body = admin.post("/api/settings/vision/test", json=openai_form()).json()
    assert body["ok"] is True and body["result"]["name"] == "Espresso cup"


# --- model list ---------------------------------------------------------------------------------


def test_models_list(admin, provider):
    body = admin.post("/api/settings/vision/models", json=openai_form()).json()
    assert body == {"models": ["gpt-4o", "gpt-4o-mini"], "error": ""}
    assert provider.calls[-1]["url"] == "https://api.openai.com/v1/models"


def test_models_failure_is_reported_not_raised(admin, provider):
    provider.status = 404
    r = admin.post("/api/settings/vision/models", json=openai_form())
    assert r.status_code == 200 and r.json()["models"] == [] and r.json()["error"]


# --- Add Item ----------------------------------------------------------------------------------


def test_detect_photo_is_admin_only(admin, member, provider):
    admin.put("/api/settings/vision", json=openai_form())
    assert detect(admin).status_code == 200
    n = len(provider.calls)
    assert detect(member).status_code == 403  # every call spends the admin's credit
    assert len(provider.calls) == n


def test_features_say_whether_photos_stay_local(anon, admin):
    assert anon.get("/api/auth/features").json()["vision_local"] is False
    admin.put("/api/settings/vision", json=openai_form())
    f = anon.get("/api/auth/features").json()
    assert (f["vision"], f["vision_local"]) == (True, False)
    local = {"provider": "custom", "base_url": "http://192.168.1.20:11434/v1", "model": "m", "enabled": True}
    admin.put("/api/settings/vision", json=local)
    f = anon.get("/api/auth/features").json()
    assert (f["vision"], f["vision_local"]) == (True, True)


def test_detect_photo_errors_are_readable(admin, provider):
    admin.put("/api/settings/vision", json=openai_form())
    provider.status = 401
    r = detect(admin)
    assert r.status_code == 502
    detail = r.json()["detail"]
    assert detail.startswith("Couldn't detect item details: HTTP 401")
    assert "API key was rejected" in detail and KEY not in detail
