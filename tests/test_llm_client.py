"""Tests for the LLM client: configuration, HTTP errors, timeouts, parsing."""

from __future__ import annotations

import json
import os
import socket
import urllib.error

import pytest

from ai_review.errors import (
    ConfigError,
    LLMAuthError,
    LLMConnectionError,
    LLMError,
    LLMParseError,
    LLMTimeoutError,
)
from ai_review.llm_client import LLMClient, parse_response_body

MESSAGES = [{"role": "user", "content": "review this"}]


def test_from_env_requires_all_variables() -> None:
    with pytest.raises(ConfigError) as excinfo:
        LLMClient.from_env({})

    message = str(excinfo.value)
    assert "AI_REVIEW_LLM_API_KEY" in message
    assert "AI_REVIEW_LLM_BASE_URL" in message
    assert "AI_REVIEW_LLM_MODEL" in message


def test_from_env_rejects_non_numeric_timeout() -> None:
    env = {
        "AI_REVIEW_LLM_API_KEY": "k",
        "AI_REVIEW_LLM_BASE_URL": "http://localhost/v1",
        "AI_REVIEW_LLM_MODEL": "m",
        "AI_REVIEW_LLM_TIMEOUT": "soon",
    }

    with pytest.raises(ConfigError):
        LLMClient.from_env(env)


def test_from_env_rejects_invalid_base_url() -> None:
    env = {
        "AI_REVIEW_LLM_API_KEY": "k",
        "AI_REVIEW_LLM_BASE_URL": "not-a-url",
        "AI_REVIEW_LLM_MODEL": "m",
    }

    with pytest.raises(LLMError) as excinfo:
        LLMClient.from_env(env)

    message = str(excinfo.value)
    assert "AI_REVIEW_LLM_BASE_URL" in message
    assert "http" in message


@pytest.mark.parametrize("value", ["-5", "0", "nan", "inf"])
def test_from_env_rejects_non_positive_timeout(value: str) -> None:
    env = {
        "AI_REVIEW_LLM_API_KEY": "k",
        "AI_REVIEW_LLM_BASE_URL": "http://localhost/v1",
        "AI_REVIEW_LLM_MODEL": "m",
        "AI_REVIEW_LLM_TIMEOUT": value,
    }

    with pytest.raises(ConfigError) as excinfo:
        LLMClient.from_env(env)

    assert "AI_REVIEW_LLM_TIMEOUT" in str(excinfo.value)


LLM_ENV_NAMES = (
    "AI_REVIEW_LLM_API_KEY",
    "AI_REVIEW_LLM_BASE_URL",
    "AI_REVIEW_LLM_MODEL",
    "AI_REVIEW_LLM_TIMEOUT",
)


def _clear_llm_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in LLM_ENV_NAMES:
        monkeypatch.delenv(name, raising=False)


def test_from_env_merges_dotenv(stub_llm, tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    base_url = os.environ["AI_REVIEW_LLM_BASE_URL"]
    _clear_llm_env(monkeypatch)
    (tmp_path / ".env").write_text(
        "AI_REVIEW_LLM_API_KEY=dotenv-key\n"
        f"AI_REVIEW_LLM_BASE_URL={base_url}\n"
        "AI_REVIEW_LLM_MODEL=dotenv-model\n",
        encoding="utf-8",
    )

    LLMClient.from_env().review(MESSAGES)

    request = stub_llm.requests[0]
    assert request["body"]["model"] == "dotenv-model"
    headers = {key.lower(): value for key, value in request["headers"].items()}
    assert headers["authorization"] == "Bearer dotenv-key"


def test_process_env_overrides_dotenv(stub_llm, tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AI_REVIEW_LLM_TIMEOUT", "30")
    (tmp_path / ".env").write_text(
        "AI_REVIEW_LLM_API_KEY=dotenv-key\n"
        "AI_REVIEW_LLM_MODEL=dotenv-model\n"
        "AI_REVIEW_LLM_TIMEOUT=0\n",
        encoding="utf-8",
    )

    LLMClient.from_env().review(MESSAGES)

    request = stub_llm.requests[0]
    assert request["body"]["model"] == "stub-model"
    headers = {key.lower(): value for key, value in request["headers"].items()}
    assert headers["authorization"] == "Bearer test-key"


def test_review_sends_expected_request(stub_llm) -> None:
    client = LLMClient.from_env()

    result = client.review(MESSAGES)

    assert len(stub_llm.requests) == 1
    request = stub_llm.requests[0]
    assert request["body"]["model"] == "stub-model"
    assert request["body"]["messages"] == MESSAGES
    assert request["body"]["temperature"] == 0
    headers = {key.lower(): value for key, value in request["headers"].items()}
    assert headers["authorization"] == "Bearer test-key"
    assert len(result.findings) == 1
    finding = result.findings[0]
    assert finding.file == "shipping.py"
    assert finding.line == 3
    assert finding.condition == "订单金额恰好为 100"


def test_review_requests_non_stream(stub_llm) -> None:
    client = LLMClient.from_env()

    client.review(MESSAGES)

    assert stub_llm.requests[0]["body"]["stream"] is False


def test_auth_failure_is_reported(stub_llm) -> None:
    stub_llm.status = 401
    client = LLMClient.from_env()

    with pytest.raises(LLMAuthError):
        client.review(MESSAGES)


def test_server_error_is_reported(stub_llm) -> None:
    stub_llm.status = 500
    client = LLMClient.from_env()

    with pytest.raises(LLMError) as excinfo:
        client.review(MESSAGES)

    assert not isinstance(excinfo.value, LLMAuthError)
    assert "500" in str(excinfo.value)


def test_connection_error(monkeypatch: pytest.MonkeyPatch) -> None:
    def fail(*args: object, **kwargs: object) -> None:
        raise urllib.error.URLError(ConnectionRefusedError("refused"))

    monkeypatch.setattr("urllib.request.urlopen", fail)
    client = LLMClient("k", "http://127.0.0.1:9/v1", "m")

    with pytest.raises(LLMConnectionError):
        client.review(MESSAGES)


def test_timeout(monkeypatch: pytest.MonkeyPatch) -> None:
    def slow(*args: object, **kwargs: object) -> None:
        raise socket.timeout("timed out")

    monkeypatch.setattr("urllib.request.urlopen", slow)
    client = LLMClient("k", "http://127.0.0.1:9/v1", "m", timeout=1.5)

    with pytest.raises(LLMTimeoutError) as excinfo:
        client.review(MESSAGES)

    assert "1.5" in str(excinfo.value)


def test_unparseable_envelope() -> None:
    with pytest.raises(LLMParseError):
        parse_response_body(b"not json")


def test_sse_body_is_rejected_with_clear_message() -> None:
    body = b'data: {"choices": []}\n\ndata: [DONE]\n\n'

    with pytest.raises(LLMParseError) as excinfo:
        parse_response_body(body)

    assert "SSE" in str(excinfo.value)


def test_missing_choices() -> None:
    with pytest.raises(LLMParseError):
        parse_response_body(json.dumps({"result": "ok"}).encode("utf-8"))


def test_content_not_json() -> None:
    body = json.dumps({"choices": [{"message": {"content": "抱歉，无法解析"}}]}).encode("utf-8")

    with pytest.raises(LLMParseError):
        parse_response_body(body)


def test_findings_must_be_array() -> None:
    content = json.dumps({"summary": "x", "findings": "none"})
    body = json.dumps({"choices": [{"message": {"content": content}}]}).encode("utf-8")

    with pytest.raises(LLMParseError):
        parse_response_body(body)


def test_code_fence_is_tolerated() -> None:
    content = "```json\n" + json.dumps({"summary": "ok", "findings": []}) + "\n```"
    body = json.dumps({"choices": [{"message": {"content": content}}]}).encode("utf-8")

    result = parse_response_body(body)

    assert result.summary == "ok"
    assert result.findings == []


def test_line_as_string_is_normalized() -> None:
    content = json.dumps(
        {"summary": "x", "findings": [{"file": "a.py", "line": "12", "title": "t"}]}
    )
    body = json.dumps({"choices": [{"message": {"content": content}}]}).encode("utf-8")

    result = parse_response_body(body)

    assert result.findings[0].line == 12


def test_invalid_line_becomes_none() -> None:
    content = json.dumps(
        {"summary": "x", "findings": [{"file": "a.py", "line": "third", "title": "t"}]}
    )
    body = json.dumps({"choices": [{"message": {"content": content}}]}).encode("utf-8")

    assert parse_response_body(body).findings[0].line is None


def test_http_json_error_is_not_mistaken_for_findings() -> None:
    content = json.dumps({"error": "boom"})
    body = json.dumps({"choices": [{"message": {"content": content}}]}).encode("utf-8")

    with pytest.raises(LLMParseError):
        parse_response_body(body)
