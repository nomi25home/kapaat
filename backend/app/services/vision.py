"""AI from photo: identify an item from a photo with an OpenAI-compatible vision model.

Where the configuration comes from, in order of precedence:

1. Settings an admin saved under Settings → AI from photo (the ``vision`` AppSetting row).
   Once that row exists it is used on its own; the env vars below are ignored.
2. Otherwise the ``VISION_API_BASE`` / ``VISION_API_KEY`` / ``VISION_MODEL`` env vars, so
   deployments configured before the settings screen existed keep working unchanged:
   a set ``VISION_API_BASE`` turns the feature on, the key is optional, and an unset
   ``VISION_MODEL`` means ``auto`` (what an OpenAI-compatible router such as freellmapi expects).
3. Otherwise the feature is off — the default for a fresh install.

The API key is stored server-side only, encrypted at rest under SECRET_KEY (services/secretbox.py).
:func:`public_config` is the only shape that leaves the API, and it carries a masked hint
instead of the key; error messages from providers have the key redacted.
"""

import base64
import io
import ipaddress
import json
import logging
import re
import time
from dataclasses import dataclass, field, replace
from pathlib import Path
from urllib.parse import urlparse

import httpx
from PIL import Image, ImageOps, UnidentifiedImageError
from sqlalchemy.orm import Session

from ..config import get_settings
from ..models import AppSetting
from . import secretbox

SETTINGS_KEY = "vision"
log = logging.getLogger("kapaat.vision")
SAMPLE_IMAGE = Path(__file__).resolve().parent.parent / "assets" / "vision-sample.jpg"

_MAX_ATTEMPTS = 2
_RETRY_DELAY_S = 1.5
TIMEOUT_S = 60  # local models on a CPU can take a while
MODELS_TIMEOUT_S = 10
MAX_MODELS = 500

# Provider presets for the settings screen. Each pre-fills the base URL and a current,
# inexpensive vision-capable model; both stay editable. "Custom" leaves them blank.
PRESETS: list[dict] = [
    {"id": "openai", "label": "OpenAI", "base_url": "https://api.openai.com/v1",
     "model": "gpt-4o-mini", "key_required": True, "local": False},
    {"id": "openrouter", "label": "OpenRouter", "base_url": "https://openrouter.ai/api/v1",
     "model": "google/gemini-2.5-flash", "key_required": True, "local": False},
    {"id": "gemini", "label": "Google Gemini",
     "base_url": "https://generativelanguage.googleapis.com/v1beta/openai",
     "model": "gemini-2.5-flash", "key_required": True, "local": False},
    {"id": "ollama", "label": "Ollama (local)", "base_url": "http://host.docker.internal:11434/v1",
     "model": "qwen2.5vl:7b", "key_required": False, "local": True},
    {"id": "lmstudio", "label": "LM Studio (local)", "base_url": "http://host.docker.internal:1234/v1",
     "model": "qwen2.5-vl-7b-instruct", "key_required": False, "local": True},
    {"id": "custom", "label": "Custom (OpenAI-compatible)", "base_url": "", "model": "",
     "key_required": False, "local": False},
]  # fmt: skip
PRESET_BY_ID = {p["id"]: p for p in PRESETS}

PROMPT = (
    "Identify this household/garage item from its photo for an inventory app. "
    "Respond with strict JSON only, no markdown fences, no extra text, with exactly these keys: "
    '{"name": <short item name>, "category": <one or two word category>, '
    '"notes": <a short (under 15 words) plain description>, "tags": [<up to 4 lowercase keyword tags>], '
    '"manufacturer": <brand printed or clearly visible on the item, else "">, '
    '"model": <model name or number printed on the item, else "">}. '
    "The angle-bracket placeholders describe what each value should contain — "
    "replace every one of them with your own best guess about THIS photo. "
    "Never return a placeholder, example, or the schema itself as a value."
)

# If a model ignores the instructions and echoes the schema's placeholder wording
# back as a literal value, treat that as a failed detection rather than real data.
_PLACEHOLDER_MARKERS = (
    "short item name",
    "one or two word category",
    "plain description",
    "keyword tag",
    "brand printed",
    "model name or number",
)


# --- configuration -------------------------------------------------------------------


@dataclass
class VisionConfig:
    provider: str = "custom"
    base_url: str = ""
    model: str = ""
    api_key: str = field(default="", repr=False)  # never in reprs, logs or tracebacks
    enabled: bool = False
    source: str = "none"  # settings | env | none
    key_unreadable: bool = False  # a saved key exists but SECRET_KEY no longer decrypts it

    @property
    def configured(self) -> bool:
        return bool(self.base_url and self.model)

    @property
    def active(self) -> bool:
        return self.enabled and self.configured

    @property
    def key_required(self) -> bool:
        return bool(PRESET_BY_ID.get(self.provider, {}).get("key_required"))


def env_config() -> VisionConfig:
    s = get_settings()
    base = s.vision_api_base.strip()
    if not base:
        return VisionConfig()
    return VisionConfig(
        provider="custom",
        base_url=base,
        model=s.vision_model.strip() or "auto",
        api_key=s.vision_api_key.strip(),
        enabled=True,
        source="env",
    )


def load_config(db: Session) -> VisionConfig:
    row = db.get(AppSetting, SETTINGS_KEY)
    if row is None or not row.value:
        return env_config()
    v = row.value
    provider = v.get("provider") if v.get("provider") in PRESET_BY_ID else "custom"
    key, unreadable = "", False
    try:
        key = secretbox.unseal(str(v.get("api_key_sealed") or ""))
    except secretbox.Unreadable:
        # Saved under a different SECRET_KEY: treat as no key, and tell the admin to re-enter it.
        log.warning(
            "The saved AI from photo API key can't be decrypted (SECRET_KEY changed?); enter it again."
        )
        unreadable = True
    return VisionConfig(
        provider=provider,
        base_url=str(v.get("base_url") or ""),
        model=str(v.get("model") or ""),
        api_key=key,
        enabled=bool(v.get("enabled")),
        source="settings",
        key_unreadable=unreadable,
    )


def save_config(db: Session, cfg: VisionConfig) -> VisionConfig:
    """Store the config. The key is encrypted (see secretbox); it is never stored in plain text."""
    row = db.get(AppSetting, SETTINGS_KEY) or AppSetting(key=SETTINGS_KEY, value={})
    row.value = {
        "provider": cfg.provider,
        "base_url": cfg.base_url,
        "model": cfg.model,
        "api_key_sealed": secretbox.seal(cfg.api_key),
        "enabled": cfg.enabled,
    }
    db.merge(row)
    return replace(cfg, source="settings", key_unreadable=False)


def same_server(a: str, b: str) -> bool:
    pa, pb = urlparse(a.strip()), urlparse(b.strip())
    return (pa.scheme, pa.netloc.lower()) == (pb.scheme, pb.netloc.lower())


def apply_form(
    current: VisionConfig,
    *,
    provider: str,
    base_url: str,
    model: str,
    api_key: str | None,
    clear_key: bool,
    enabled: bool,
) -> VisionConfig:
    """The config a settings form describes, on top of what's stored.

    A blank key keeps the stored one — but only while the server stays the same, so a
    saved key is never sent to an address it wasn't entered for.
    """
    base_url = base_url.strip()
    new_key = (api_key or "").strip()
    if new_key:
        key = new_key
    elif clear_key or not same_server(base_url, current.base_url):
        key = ""
    else:
        key = current.api_key
    return VisionConfig(
        provider=provider if provider in PRESET_BY_ID else "custom",
        base_url=base_url,
        model=model.strip(),
        api_key=key,
        enabled=enabled,
        source=current.source,
    )


def key_hint(key: str) -> str:
    return f"…{key[-4:]}" if len(key) > 8 else ""


def public_config(cfg: VisionConfig) -> dict:
    """Everything the settings screen needs — never the key itself."""
    return {
        "provider": cfg.provider,
        "base_url": cfg.base_url,
        "model": cfg.model,
        "enabled": cfg.enabled,
        "active": cfg.active,
        "source": cfg.source,
        "key_set": bool(cfg.api_key),
        "key_hint": key_hint(cfg.api_key),
        "key_unreadable": cfg.key_unreadable,
        "local": is_local(cfg),
    }


def is_local(cfg: VisionConfig) -> bool:
    """Whether photos stay on the user's own network (a local preset, or a loopback/LAN address)."""
    host = _host(cfg.base_url)
    return bool(PRESET_BY_ID.get(cfg.provider, {}).get("local")) or _is_loopback(host) or _is_private(host)


def features(cfg: VisionConfig) -> dict:
    """The public feature flags. AI from photo itself is admin-only (it spends the admin's credit)."""
    return {"vision": cfg.active, "vision_local": cfg.active and is_local(cfg)}


# --- errors ----------------------------------------------------------------------------


class VisionError(ValueError):
    """A detection failure explained for people: what happened, plus what to do about it."""

    def __init__(self, message: str, hint: str = "", status: int | None = None):
        super().__init__(message)
        self.message = message
        self.hint = hint
        self.status = status

    def as_dict(self) -> dict:
        return {"status": self.status, "message": self.message, "hint": self.hint}

    def summary(self) -> str:
        head = f"HTTP {self.status}: {self.message}" if self.status else self.message
        return f"{head.rstrip('.')}. {self.hint}" if self.hint else head


def redact(text: str, key: str) -> str:
    return text.replace(key, "[redacted]") if key and len(key) >= 4 else text


def _host(base_url: str) -> str:
    return (urlparse(base_url).hostname or "").lower()


def _is_loopback(host: str) -> bool:
    if host in {"localhost", "0.0.0.0"}:  # noqa: S104 - a hostname check, not a bind
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def _is_private(host: str) -> bool:
    if host == "host.docker.internal" or host.endswith((".local", ".lan", ".home", ".internal")):
        return True
    try:
        return ipaddress.ip_address(host).is_private
    except ValueError:
        return "." not in host  # a bare name like "ollama" — another container or LAN host


def unreachable_hint(cfg: VisionConfig) -> str:
    host = _host(cfg.base_url)
    if _is_loopback(host):
        return (
            "Inside Docker, “localhost” is the Kapaat container itself. Use host.docker.internal "
            "for a model server on the same machine as Docker, or that machine's LAN IP address."
        )
    if PRESET_BY_ID.get(cfg.provider, {}).get("local") or _is_private(host):
        return (
            "The address has to be reachable from the Kapaat server container, not just from your "
            "laptop. Check the model server is running and listening on the network "
            "(Ollama: OLLAMA_HOST=0.0.0.0; LM Studio: “Serve on Local Network”)."
        )
    return "Check the base URL, and that the Kapaat server can reach the internet."


def _provider_message(resp: httpx.Response) -> str:
    try:
        body = resp.json()
    except ValueError:
        body = None
    if isinstance(body, list) and body and isinstance(body[0], dict):
        body = body[0]  # Gemini wraps its error object in a list
    msg = ""
    if isinstance(body, dict):
        err = body.get("error")
        if isinstance(err, dict):
            msg = err.get("message") or ""
        elif isinstance(err, str):
            msg = err
        msg = msg or body.get("message") or body.get("detail") or ""
        if not isinstance(msg, str):
            msg = json.dumps(msg)
    msg = msg or resp.text or resp.reason_phrase
    return " ".join(msg.split())[:300]


def _status_hint(status: int, message: str) -> str:
    if status in (401, 403):
        return "The API key was rejected. Check it was copied in full and is active for this provider."
    if status == 404:
        return (
            "Wrong base URL or model name. The base URL usually ends in /v1, "
            "and the model has to exist on this server."
        )
    if status in (402, 429):
        return "The provider is rate-limiting you or the account is out of credit. Wait a moment, or check billing."
    if status == 400:
        if re.search(r"image|vision|multimodal|modalit", message, re.I):
            return "This model doesn't seem to accept images. Pick a vision-capable model."
        return "The server rejected the request. Check the model name."
    if status >= 500:
        return "The provider had a problem on its side. Try again in a minute."
    return ""


def explain(exc: Exception, cfg: VisionConfig) -> VisionError:
    """Turn any failure on the detection path into a VisionError a person can act on."""
    if isinstance(exc, VisionError):
        return exc
    key = cfg.api_key
    if isinstance(exc, httpx.HTTPStatusError):
        status = exc.response.status_code
        message = redact(_provider_message(exc.response), key)
        return VisionError(message, _status_hint(status, message), status)
    if isinstance(exc, (httpx.UnsupportedProtocol, httpx.InvalidURL)):
        return VisionError(
            "The base URL isn't valid.",
            "It should look like https://api.example.com/v1 or http://192.168.1.10:11434/v1.",
        )
    if isinstance(exc, httpx.ReadTimeout):
        return VisionError(
            f"The model server accepted the connection but didn't answer within {TIMEOUT_S} seconds.",
            "Local models on a CPU can be slow: try a smaller vision model, or check the server isn't overloaded.",
        )
    if isinstance(exc, httpx.TransportError):
        detail = redact(str(exc), key)[:200]
        host = _host(cfg.base_url) or cfg.base_url
        message = f"Couldn't connect to {host}" + (f" ({detail})" if detail else "") + "."
        return VisionError(message, unreachable_hint(cfg))
    if isinstance(exc, UnidentifiedImageError):
        return VisionError("That file is not a readable image.")
    if isinstance(exc, (KeyError, IndexError, TypeError, AttributeError, json.JSONDecodeError)):
        return VisionError(
            "The server answered, but not in the OpenAI chat-completions format.",
            "Check the base URL points at an OpenAI-compatible API (it usually ends in /v1).",
        )
    return VisionError(redact(str(exc), key)[:300] or "AI detection failed.")


# --- the detection path ---------------------------------------------------------------


def _headers(cfg: VisionConfig) -> dict:
    # Keyless local endpoints (Ollama, LM Studio) get no Authorization header at all.
    return {"Authorization": f"Bearer {cfg.api_key}"} if cfg.api_key else {}


def _endpoint(cfg: VisionConfig, path: str) -> str:
    return f"{cfg.base_url.strip().rstrip('/')}/{path}"


def _chat(cfg: VisionConfig, body: dict) -> httpx.Response:
    url = _endpoint(cfg, "chat/completions")
    attempt = 0
    while True:
        attempt += 1
        try:
            resp = httpx.post(url, headers=_headers(cfg), json=body, timeout=TIMEOUT_S)
        except (httpx.UnsupportedProtocol, httpx.InvalidURL):
            raise
        except httpx.TransportError:
            # A multi-provider router can be transiently slow or down; one retry
            # often lands on a different, healthy provider.
            if attempt >= _MAX_ATTEMPTS:
                raise
            time.sleep(_RETRY_DELAY_S)
            continue
        if resp.status_code == 400 and "response_format" in body:
            # Some OpenAI-compatible servers don't support JSON mode and reject the whole
            # request. The prompt already asks for JSON, so try once more without it.
            body = {k: v for k, v in body.items() if k != "response_format"}
            continue
        if (resp.status_code >= 500 or resp.status_code == 429) and attempt < _MAX_ATTEMPTS:
            time.sleep(_RETRY_DELAY_S)
            continue
        resp.raise_for_status()
        return resp


_THINK = re.compile(r"<think>.*?</think>", re.S | re.I)
_FENCE = re.compile(r"```[ \t]*(?:json)?[ \t]*\n?(.*?)```", re.S | re.I)


def _message_text(content) -> str:
    if isinstance(content, list):  # content parts
        return "".join(p.get("text", "") for p in content if isinstance(p, dict))
    return content if isinstance(content, str) else ""


def _first_object(text: str) -> dict | None:
    """The first balanced {...} in text that parses as a JSON object."""
    start = text.find("{")
    while start != -1:
        depth, in_str, esc = 0, False, False
        for i in range(start, len(text)):
            ch = text[i]
            if in_str:
                if esc:
                    esc = False
                elif ch == "\\":
                    esc = True
                elif ch == '"':
                    in_str = False
            elif ch == '"':
                in_str = True
            elif ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    try:
                        value = json.loads(text[start : i + 1])
                    except ValueError:
                        break
                    if isinstance(value, dict):
                        return value
                    break
        start = text.find("{", start + 1)
    return None


def parse_json(text: str) -> dict:
    """Read the model's JSON even when it's fenced in markdown or surrounded by prose."""
    text = _THINK.sub("", text).strip()
    candidates = [m.group(1).strip() for m in _FENCE.finditer(text)] + [text]
    for candidate in candidates:
        try:
            value = json.loads(candidate)
        except ValueError:
            continue
        if isinstance(value, dict):
            return value
    for candidate in candidates:
        value = _first_object(candidate)
        if value is not None:
            return value
    raise VisionError(
        "The model replied, but not with the JSON Kapaat asked for.",
        "Try another model — small models sometimes ignore the requested format.",
    )


def _text(value, limit: int | None = None) -> str:
    if value is None:
        return ""
    text = str(value).strip()
    return text[:limit] if limit else text


def _tags(value) -> list[str]:
    if isinstance(value, str):
        value = value.split(",")
    if not isinstance(value, list):
        return []
    return [str(t).strip().lower() for t in value if str(t).strip()][:4]


def _jpeg_b64(data: bytes) -> str:
    img = Image.open(io.BytesIO(data))
    img = ImageOps.exif_transpose(img).convert("RGB")
    img.thumbnail((768, 768))
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=80)
    return base64.b64encode(buf.getvalue()).decode()


def detect_item(data: bytes, cfg: VisionConfig) -> dict:
    """Ask the configured model what's in the photo. Raises VisionError on any failure."""
    if not cfg.configured:
        raise VisionError(
            "AI from photo isn't set up.", "An admin can set it up under Settings → AI from photo."
        )
    try:
        b64 = _jpeg_b64(data)
        resp = _chat(
            cfg,
            {
                "model": cfg.model,
                "messages": [
                    {
                        "role": "user",
                        "content": [
                            {"type": "text", "text": PROMPT},
                            {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64}"}},
                        ],
                    }
                ],
                "max_tokens": 300,
                "response_format": {"type": "json_object"},
            },
        )
        content = _message_text(resp.json()["choices"][0]["message"]["content"])
    except (
        httpx.HTTPError,
        UnidentifiedImageError,
        OSError,
        KeyError,
        IndexError,
        TypeError,
        ValueError,
    ) as exc:
        raise explain(exc, cfg) from exc
    parsed = parse_json(content)
    result = {
        "name": _text(parsed.get("name"), 200),
        "category": _text(parsed.get("category"), 80),
        "notes": _text(parsed.get("notes")),
        "tags": _tags(parsed.get("tags")),
        "manufacturer": _text(parsed.get("manufacturer"), 120),
        "model": _text(parsed.get("model"), 120),
    }
    fields_text = " ".join(
        [
            result["name"],
            result["category"],
            result["notes"],
            result["manufacturer"],
            result["model"],
            *result["tags"],
        ]
    ).lower()
    if any(marker in fields_text for marker in _PLACEHOLDER_MARKERS):
        raise VisionError(
            "The model echoed the prompt's template instead of describing the photo.",
            "Try again, or pick a stronger vision model.",
        )
    if not result["name"]:
        raise VisionError(
            "The model replied, but didn't name the item.", "Try again, or pick a stronger vision model."
        )
    return result


def list_models(cfg: VisionConfig) -> list[str]:
    """Model ids the endpoint offers (GET /models). Raises VisionError on failure."""
    if not cfg.base_url:
        return []
    try:
        resp = httpx.get(_endpoint(cfg, "models"), headers=_headers(cfg), timeout=MODELS_TIMEOUT_S)
        resp.raise_for_status()
        body = resp.json()
        items = body.get("data", body.get("models", [])) if isinstance(body, dict) else body
        ids = set()
        for m in items if isinstance(items, list) else []:
            mid = (m.get("id") or m.get("name") or "") if isinstance(m, dict) else str(m)
            mid = str(mid).strip().removeprefix("models/")
            if mid:
                ids.add(mid)
    except (httpx.HTTPError, ValueError, AttributeError, TypeError) as exc:
        raise explain(exc, cfg) from exc
    return sorted(ids, key=str.lower)[:MAX_MODELS]
