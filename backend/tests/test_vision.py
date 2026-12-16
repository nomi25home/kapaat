import io

import httpx
import pytest
from fastapi import HTTPException
from PIL import Image

from app.config import get_settings
from app.services import vision


def _jpeg_bytes() -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (4, 4), "red").save(buf, "JPEG")
    return buf.getvalue()


def _response(url: str, body: dict) -> httpx.Response:
    return httpx.Response(200, json=body, request=httpx.Request("POST", url))


@pytest.fixture
def vision_configured(monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "vision_api_base", "https://freellmapi.test/v1")
    monkeypatch.setattr(s, "vision_api_key", "test-key")
    return s


def test_detect_item_parses_json_fields(vision_configured, monkeypatch):
    def fake_post(url, **kwargs):
        assert url == "https://freellmapi.test/v1/chat/completions"
        assert kwargs["headers"]["Authorization"] == "Bearer test-key"
        content = '{"name": " Cordless drill ", "category": "Tools", "notes": "A red drill", "tags": ["Drill", " power-tool", ""]}'
        return _response(url, {"choices": [{"message": {"content": content}}]})

    monkeypatch.setattr(httpx, "post", fake_post)
    assert vision.detect_item(_jpeg_bytes()) == {
        "name": "Cordless drill",
        "category": "Tools",
        "notes": "A red drill",
        "tags": ["drill", "power-tool"],
        "manufacturer": "",
        "model": "",
    }


def test_detect_item_reads_manufacturer_and_model(vision_configured, monkeypatch):
    content = (
        '{"name": "Drill", "category": "Tools", "notes": "", "tags": [], '
        '"manufacturer": " DeWalt ", "model": "DCD771"}'
    )
    monkeypatch.setattr(
        httpx, "post", lambda url, **kw: _response(url, {"choices": [{"message": {"content": content}}]})
    )
    result = vision.detect_item(_jpeg_bytes())
    assert (result["manufacturer"], result["model"]) == ("DeWalt", "DCD771")


def test_detect_item_treats_null_manufacturer_as_empty(vision_configured, monkeypatch):
    content = (
        '{"name": "Mug", "category": "Kitchen", "notes": "", "tags": [], "manufacturer": null, "model": null}'
    )
    monkeypatch.setattr(
        httpx, "post", lambda url, **kw: _response(url, {"choices": [{"message": {"content": content}}]})
    )
    result = vision.detect_item(_jpeg_bytes())
    assert (result["manufacturer"], result["model"]) == ("", "")


def test_detect_item_raises_on_upstream_error(vision_configured, monkeypatch):
    monkeypatch.setattr(
        httpx, "post", lambda url, **kwargs: httpx.Response(500, request=httpx.Request("POST", url))
    )
    monkeypatch.setattr(vision.time, "sleep", lambda _: None)
    with pytest.raises(httpx.HTTPStatusError):
        vision.detect_item(_jpeg_bytes())


def test_detect_item_retries_once_after_transient_error(vision_configured, monkeypatch):
    calls = []

    def fake_post(url, **kwargs):
        calls.append(url)
        if len(calls) == 1:
            raise httpx.ReadTimeout("timed out", request=httpx.Request("POST", url))
        content = '{"name": "Drill", "category": "Tools", "notes": "A drill", "tags": []}'
        return _response(url, {"choices": [{"message": {"content": content}}]})

    monkeypatch.setattr(httpx, "post", fake_post)
    monkeypatch.setattr(vision.time, "sleep", lambda _: None)
    result = vision.detect_item(_jpeg_bytes())
    assert len(calls) == 2
    assert result["name"] == "Drill"


def test_detect_item_raises_when_model_echoes_schema(vision_configured, monkeypatch):
    content = (
        '{"name": "short item name", "category": "one or two word category", '
        '"notes": "a short plain description", "tags": ["keyword tag"]}'
    )
    monkeypatch.setattr(
        httpx, "post", lambda url, **kwargs: _response(url, {"choices": [{"message": {"content": content}}]})
    )
    with pytest.raises(ValueError):
        vision.detect_item(_jpeg_bytes())


def test_detect_item_raises_on_bad_json(vision_configured, monkeypatch):
    monkeypatch.setattr(
        httpx,
        "post",
        lambda url, **kwargs: _response(url, {"choices": [{"message": {"content": "not json"}}]}),
    )
    with pytest.raises(ValueError):
        vision.detect_item(_jpeg_bytes())


def test_detect_item_disabled_without_config(monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "vision_api_base", "")
    with pytest.raises(HTTPException):
        vision.detect_item(_jpeg_bytes())
