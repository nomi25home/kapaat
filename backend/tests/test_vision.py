"""The detection path in services/vision.py. The HTTP layer is mocked: no real provider calls."""

import io

import httpx
import pytest
from PIL import Image

from app.services import vision
from app.services.vision import VisionConfig, VisionError

CFG = VisionConfig(
    base_url="https://router.test/v1", model="auto", api_key="sk-test-key-123456", enabled=True
)
GOOD = '{"name": "Drill", "category": "Tools", "notes": "A drill", "tags": ["drill"]}'


def _jpeg_bytes() -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (4, 4), "red").save(buf, "JPEG")
    return buf.getvalue()


def _response(url: str, body, status: int = 200) -> httpx.Response:
    return httpx.Response(status, json=body, request=httpx.Request("POST", url))


def _reply(content) -> dict:
    return {"choices": [{"message": {"content": content}}]}


@pytest.fixture(autouse=True)
def no_sleep(monkeypatch):
    monkeypatch.setattr(vision.time, "sleep", lambda _: None)


def answer(monkeypatch, content, calls: list | None = None):
    def fake_post(url, **kwargs):
        if calls is not None:
            calls.append(kwargs)
        return _response(url, _reply(content))

    monkeypatch.setattr(httpx, "post", fake_post)


def test_detect_item_parses_json_fields(monkeypatch):
    calls = []
    content = '{"name": " Cordless drill ", "category": "Tools", "notes": "A red drill", "tags": ["Drill", " power-tool", ""]}'
    answer(monkeypatch, content, calls)
    assert vision.detect_item(_jpeg_bytes(), CFG) == {
        "name": "Cordless drill",
        "category": "Tools",
        "notes": "A red drill",
        "tags": ["drill", "power-tool"],
        "manufacturer": "",
        "model": "",
    }
    assert calls[0]["headers"]["Authorization"] == "Bearer sk-test-key-123456"
    assert calls[0]["json"]["model"] == "auto"
    assert calls[0]["json"]["response_format"] == {"type": "json_object"}


def test_detect_item_posts_to_chat_completions(monkeypatch):
    urls = []
    monkeypatch.setattr(httpx, "post", lambda url, **kw: urls.append(url) or _response(url, _reply(GOOD)))
    vision.detect_item(_jpeg_bytes(), VisionConfig(base_url="https://router.test/v1/", model="m"))
    assert urls == ["https://router.test/v1/chat/completions"]


def test_keyless_request_sends_no_authorization_header(monkeypatch):
    calls = []
    answer(monkeypatch, GOOD, calls)
    local = VisionConfig(
        provider="ollama", base_url="http://host.docker.internal:11434/v1", model="qwen2.5vl:7b"
    )
    assert vision.detect_item(_jpeg_bytes(), local)["name"] == "Drill"
    assert "Authorization" not in calls[0]["headers"]


def test_reads_manufacturer_and_model_and_null_as_empty(monkeypatch):
    answer(monkeypatch, '{"name": "Drill", "tags": [], "manufacturer": " DeWalt ", "model": "DCD771"}')
    result = vision.detect_item(_jpeg_bytes(), CFG)
    assert (result["manufacturer"], result["model"]) == ("DeWalt", "DCD771")
    answer(monkeypatch, '{"name": "Mug", "tags": [], "manufacturer": null, "model": null}')
    result = vision.detect_item(_jpeg_bytes(), CFG)
    assert (result["manufacturer"], result["model"]) == ("", "")


@pytest.mark.parametrize(
    "content",
    [
        f"```json\n{GOOD}\n```",
        f"```\n{GOOD}\n```",
        f"Sure! Here is the JSON you asked for:\n\n{GOOD}\n\nLet me know if you need anything else.",
        f"Here you go:\n```json\n{GOOD}\n```\nHope that helps.",
        f"<think>The photo shows {{a drill}}, I think.</think>\n{GOOD}",
        'The item: {"name": "Drill", "notes": "has a } brace and a \\" quote", "tags": []} done.',
        [{"type": "text", "text": f"```json\n{GOOD}\n```"}],
    ],
    ids=[
        "fenced-json",
        "fenced",
        "prose",
        "fenced-in-prose",
        "think-block",
        "braces-in-strings",
        "content-parts",
    ],
)
def test_tolerates_fences_and_prose(monkeypatch, content):
    answer(monkeypatch, content)
    assert vision.detect_item(_jpeg_bytes(), CFG)["name"] == "Drill"


def test_comma_separated_tags_string(monkeypatch):
    answer(monkeypatch, '{"name": "Drill", "tags": "Power, Tools"}')
    assert vision.detect_item(_jpeg_bytes(), CFG)["tags"] == ["power", "tools"]


def test_not_json_is_a_readable_error(monkeypatch):
    answer(monkeypatch, "I see a red drill on a bench.")
    with pytest.raises(VisionError) as e:
        vision.detect_item(_jpeg_bytes(), CFG)
    assert "not with the JSON" in e.value.message and "another model" in e.value.hint


def test_retries_without_response_format_after_400(monkeypatch):
    calls = []

    def fake_post(url, **kwargs):
        calls.append(kwargs["json"])
        if "response_format" in kwargs["json"]:
            return _response(url, {"error": {"message": "response_format is not supported"}}, 400)
        return _response(url, _reply(GOOD))

    monkeypatch.setattr(httpx, "post", fake_post)
    assert vision.detect_item(_jpeg_bytes(), CFG)["name"] == "Drill"
    assert len(calls) == 2 and "response_format" not in calls[1]


def test_a_400_without_response_format_is_not_retried_again(monkeypatch):
    calls = []

    def fake_post(url, **kwargs):
        calls.append(1)
        return _response(url, {"error": {"message": "model 'x' does not support image input"}}, 400)

    monkeypatch.setattr(httpx, "post", fake_post)
    with pytest.raises(VisionError) as e:
        vision.detect_item(_jpeg_bytes(), CFG)
    assert len(calls) == 2
    assert e.value.status == 400 and "vision-capable" in e.value.hint


def test_retries_once_after_transient_error(monkeypatch):
    calls = []

    def fake_post(url, **kwargs):
        calls.append(url)
        if len(calls) == 1:
            raise httpx.ReadTimeout("timed out", request=httpx.Request("POST", url))
        return _response(url, _reply(GOOD))

    monkeypatch.setattr(httpx, "post", fake_post)
    assert vision.detect_item(_jpeg_bytes(), CFG)["name"] == "Drill"
    assert len(calls) == 2


def test_server_error_retried_once_then_explained(monkeypatch):
    calls = []

    def fake_post(url, **kwargs):
        calls.append(url)
        return _response(url, {"error": {"message": "upstream overloaded"}}, 503)

    monkeypatch.setattr(httpx, "post", fake_post)
    with pytest.raises(VisionError) as e:
        vision.detect_item(_jpeg_bytes(), CFG)
    assert len(calls) == 2
    assert (e.value.status, e.value.message) == (503, "upstream overloaded")


@pytest.mark.parametrize(
    ("status", "body", "message", "hint"),
    [
        (
            401,
            {"error": {"message": "Incorrect API key provided"}},
            "Incorrect API key provided",
            "key was rejected",
        ),
        (
            404,
            {"error": {"message": "The model `gpt-nope` does not exist"}},
            "does not exist",
            "Wrong base URL or model",
        ),
        (429, {"error": "Rate limit exceeded"}, "Rate limit exceeded", "rate-limiting"),
        (404, "404 page not found", "404 page not found", "Wrong base URL or model"),
        (
            403,
            [{"error": {"code": 403, "message": "API key not valid"}}],
            "API key not valid",
            "key was rejected",
        ),
    ],
)
def test_http_errors_keep_status_and_provider_message(monkeypatch, status, body, message, hint):
    monkeypatch.setattr(httpx, "post", lambda url, **kw: _response(url, body, status))
    with pytest.raises(VisionError) as e:
        vision.detect_item(_jpeg_bytes(), CFG)
    assert e.value.status == status
    assert message in e.value.message
    assert hint in e.value.hint


def test_provider_message_is_trimmed_and_key_redacted(monkeypatch):
    body = {"error": {"message": f"Incorrect API key provided: {CFG.api_key}. " + "x" * 1000}}
    monkeypatch.setattr(httpx, "post", lambda url, **kw: _response(url, body, 401))
    with pytest.raises(VisionError) as e:
        vision.detect_item(_jpeg_bytes(), CFG)
    assert CFG.api_key not in e.value.message and "[redacted]" in e.value.message
    assert len(e.value.message) <= 300


def _refuse(url, **kwargs):
    raise httpx.ConnectError("[Errno 111] Connection refused", request=httpx.Request("POST", url))


@pytest.mark.parametrize(
    ("base_url", "provider", "hint"),
    [
        ("http://localhost:11434/v1", "ollama", "host.docker.internal"),
        ("http://127.0.0.1:1234/v1", "custom", "host.docker.internal"),
        ("http://host.docker.internal:11434/v1", "ollama", "reachable from the Kapaat server container"),
        ("http://192.168.1.20:11434/v1", "custom", "reachable from the Kapaat server container"),
        ("https://api.example.com/v1", "custom", "reach the internet"),
    ],
)
def test_unreachable_endpoint_hints(monkeypatch, base_url, provider, hint):
    monkeypatch.setattr(httpx, "post", _refuse)
    with pytest.raises(VisionError) as e:
        vision.detect_item(_jpeg_bytes(), VisionConfig(provider=provider, base_url=base_url, model="m"))
    assert e.value.status is None
    assert "Couldn't connect" in e.value.message and "Connection refused" in e.value.message
    assert hint in e.value.hint


def test_timeout_is_explained(monkeypatch):
    def slow(url, **kwargs):
        raise httpx.ReadTimeout("timed out", request=httpx.Request("POST", url))

    monkeypatch.setattr(httpx, "post", slow)
    with pytest.raises(VisionError) as e:
        vision.detect_item(_jpeg_bytes(), CFG)
    assert "didn't answer within" in e.value.message


def test_non_openai_response_is_explained(monkeypatch):
    monkeypatch.setattr(httpx, "post", lambda url, **kw: _response(url, {"result": "ok"}))
    with pytest.raises(VisionError) as e:
        vision.detect_item(_jpeg_bytes(), CFG)
    assert "chat-completions format" in e.value.message


def test_raises_when_model_echoes_schema(monkeypatch):
    answer(
        monkeypatch,
        '{"name": "short item name", "category": "one or two word category", '
        '"notes": "a short plain description", "tags": ["keyword tag"]}',
    )
    with pytest.raises(VisionError, match="echoed"):
        vision.detect_item(_jpeg_bytes(), CFG)


def test_unconfigured_raises():
    with pytest.raises(VisionError, match="isn't set up"):
        vision.detect_item(_jpeg_bytes(), VisionConfig())


def test_bundled_sample_is_a_small_jpeg():
    data = vision.SAMPLE_IMAGE.read_bytes()
    assert len(data) < 25_000
    assert Image.open(io.BytesIO(data)).format == "JPEG"


def test_summary_reads_as_one_line():
    err = VisionError("Incorrect API key provided", "The API key was rejected.", 401)
    assert err.summary() == "HTTP 401: Incorrect API key provided. The API key was rejected."


def test_list_models(monkeypatch):
    seen = {}

    def fake_get(url, **kwargs):
        seen.update(url=url, headers=kwargs["headers"])
        body = {"data": [{"id": "b-model"}, {"id": "A-model"}, {"id": "models/gemini-2.5-flash"}, {"id": ""}]}
        return httpx.Response(200, json=body, request=httpx.Request("GET", url))

    monkeypatch.setattr(httpx, "get", fake_get)
    assert vision.list_models(CFG) == ["A-model", "b-model", "gemini-2.5-flash"]
    assert seen["url"] == "https://router.test/v1/models"


def test_list_models_failure_is_a_vision_error(monkeypatch):
    monkeypatch.setattr(
        httpx, "get", lambda url, **kw: httpx.Response(404, text="nope", request=httpx.Request("GET", url))
    )
    with pytest.raises(VisionError):
        vision.list_models(CFG)
