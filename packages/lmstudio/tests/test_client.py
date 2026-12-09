"""Unit tests for the LM Studio client — no real server needed (httpx MockTransport)."""

import json

import httpx
import pytest

from lmstudio import LMStudioClient, LMStudioError, LMStudioUnavailable, extract_json


def make_client(handler) -> LMStudioClient:
    transport = httpx.MockTransport(handler)
    client = httpx.Client(base_url="http://lm.test", transport=transport, timeout=5)
    return LMStudioClient(model="prism-ml/bonsai-27b", client=client)


def ok_response(content: str, model: str = "prism-ml/bonsai-27b", finish: str = "stop"):
    return httpx.Response(
        200,
        json={
            "model": model,
            "choices": [{"message": {"content": content}, "finish_reason": finish}],
            "usage": {"total_tokens": 10},
        },
    )


# --- extract_json ---------------------------------------------------------

def test_extract_json_plain():
    assert extract_json('{"a": 1}') == {"a": 1}


def test_extract_json_fenced():
    text = 'Sure!\n```json\n{"a": 1}\n```\nDone.'
    assert extract_json(text) == {"a": 1}


def test_extract_json_bare_block():
    assert extract_json('here is result {"a": 1} hope it helps') == {"a": 1}


def test_extract_json_no_json():
    with pytest.raises(ValueError):
        extract_json("no json here")


# --- client behavior ------------------------------------------------------

def test_chat_ok():
    def handler(request):
        assert request.url.path == "/chat/completions"
        body = json.loads(request.content)
        assert body["model"] == "prism-ml/bonsai-27b"
        assert body["max_tokens"] >= 2000  # reasoning floor enforced
        return ok_response('{"suitable": true}')

    client = make_client(handler)
    result = client.chat("classify this")
    assert result.content == '{"suitable": true}'
    assert result.finish_reason == "stop"


def test_chat_json_parses_fenced():
    client = make_client(lambda req: ok_response('```json\n{"score": 68}\n```'))
    assert client.chat_json("score this") == {"score": 68}


def test_unreachable_raises_typed_error():
    def handler(request):
        raise httpx.ConnectError("connection refused")

    client = make_client(handler)
    with pytest.raises(LMStudioUnavailable):
        client.chat("hello")


def test_http_error_raises_typed_error():
    client = make_client(lambda req: httpx.Response(500, json={"error": "boom"}))
    with pytest.raises(LMStudioError):
        client.chat("hello")


def test_model_mismatch_detected():
    # LM Studio silently substitutes the loaded model for unknown ids
    client = make_client(lambda req: ok_response("{}", model="some-other-model"))
    with pytest.raises(LMStudioError, match="Model mismatch"):
        client.chat("hello")


def test_truncated_response_detected():
    client = make_client(lambda req: ok_response("", finish="length"))
    with pytest.raises(LMStudioError, match="truncated"):
        client.chat("hello")


def test_empty_content_detected():
    client = make_client(lambda req: ok_response("   "))
    with pytest.raises(LMStudioError, match="Empty content"):
        client.chat("hello")


def test_max_tokens_floor():
    captured = {}

    def handler(request):
        captured["body"] = json.loads(request.content)
        return ok_response("{}")

    client = make_client(handler)
    client.chat("x", max_tokens=100)  # below floor
    assert captured["body"]["max_tokens"] >= 2000


def test_is_available():
    client = make_client(lambda req: httpx.Response(200, json={"data": []}))
    assert client.is_available() is True

    def fail(req):
        raise httpx.ConnectError("refused")

    assert make_client(fail).is_available() is False