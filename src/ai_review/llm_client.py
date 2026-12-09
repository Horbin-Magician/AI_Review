"""OpenAI-compatible chat completion client built on the standard library."""

from __future__ import annotations

import json
import math
import os
import socket
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field

from ai_review.dotenv import load_dotenv
from ai_review.errors import (
    ConfigError,
    LLMAuthError,
    LLMConnectionError,
    LLMError,
    LLMParseError,
    LLMTimeoutError,
)

API_KEY_ENV = "AI_REVIEW_LLM_API_KEY"
BASE_URL_ENV = "AI_REVIEW_LLM_BASE_URL"
MODEL_ENV = "AI_REVIEW_LLM_MODEL"
TIMEOUT_ENV = "AI_REVIEW_LLM_TIMEOUT"
DEFAULT_TIMEOUT = 60.0


@dataclass
class Finding:
    """One issue reported by the LLM."""

    title: str = ""
    file: str = ""
    line: int | None = None
    symbol: str | None = None
    snippet: str = ""
    condition: str = ""
    impact: str = ""


@dataclass
class ReviewResult:
    """The parsed outcome of one review run."""

    summary: str = ""
    findings: list[Finding] = field(default_factory=list)


class LLMClient:
    """POST chat completions to an OpenAI-compatible gateway."""

    def __init__(self, api_key: str, base_url: str, model: str, timeout: float = DEFAULT_TIMEOUT):
        self._api_key = api_key
        self._endpoint = base_url.rstrip("/") + "/chat/completions"
        self._model = model
        self._timeout = timeout

    @classmethod
    def from_env(cls, env: os._Environ[str] | dict[str, str] | None = None) -> LLMClient:
        """Build a client from .env and environment variables, failing clearly when incomplete."""

        env = {**load_dotenv(), **os.environ} if env is None else env
        missing = [name for name in (API_KEY_ENV, BASE_URL_ENV, MODEL_ENV) if not env.get(name)]
        if missing:
            raise ConfigError(
                "缺少 LLM 配置环境变量："
                + "、".join(missing)
                + "。请按 README 在当前目录 .env 或环境变量中配置，不要把密钥写入仓库。"
            )
        parsed = urllib.parse.urlparse(env[BASE_URL_ENV])
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            raise LLMError(
                f"{BASE_URL_ENV} 无效：需要以 http:// 或 https:// 开头的完整地址"
                "（例如 https://gateway.example.com/v1）。"
            )
        try:
            timeout = float(env.get(TIMEOUT_ENV) or DEFAULT_TIMEOUT)
        except ValueError:
            raise ConfigError(f"{TIMEOUT_ENV} 必须是数字（秒）。") from None
        if not math.isfinite(timeout) or timeout <= 0:
            raise ConfigError(f"{TIMEOUT_ENV} 必须是大于 0 的秒数。")
        return cls(
            api_key=env[API_KEY_ENV],
            base_url=env[BASE_URL_ENV],
            model=env[MODEL_ENV],
            timeout=timeout,
        )

    def review(self, messages: list[dict[str, str]]) -> ReviewResult:
        """Send the messages and parse the review result."""

        payload = {"model": self._model, "messages": messages, "temperature": 0, "stream": False}
        request = urllib.request.Request(
            self._endpoint,
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self._api_key}",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=self._timeout) as response:
                body = response.read()
        except urllib.error.HTTPError as exc:
            if exc.code in (401, 403):
                raise LLMAuthError(
                    f"LLM 鉴权失败（HTTP {exc.code}），请检查 {API_KEY_ENV} 是否有效。"
                ) from exc
            raise LLMError(f"LLM 服务返回 HTTP {exc.code}：{_error_detail(exc)}") from exc
        except urllib.error.URLError as exc:
            reason = getattr(exc, "reason", exc)
            if isinstance(reason, (socket.timeout, TimeoutError)):
                raise LLMTimeoutError(_timeout_message(self._timeout)) from exc
            raise LLMConnectionError(
                f"无法连接 LLM 服务：{reason}。请检查网络与 {BASE_URL_ENV}。"
            ) from exc
        except (socket.timeout, TimeoutError) as exc:
            raise LLMTimeoutError(_timeout_message(self._timeout)) from exc
        return parse_response_body(body)


def _timeout_message(timeout: float) -> str:
    return f"LLM 请求超时（{timeout:g} 秒），请检查网络或调整 {TIMEOUT_ENV}。"


def _error_detail(exc: urllib.error.HTTPError) -> str:
    try:
        return exc.read().decode("utf-8", errors="replace")[:500]
    except (OSError, ValueError):
        return str(exc.reason)


def parse_response_body(body: bytes) -> ReviewResult:
    """Parse the gateway envelope and the JSON review content inside it."""

    if body.lstrip().startswith(b"data:"):
        raise LLMParseError(
            "LLM 响应为 SSE 流式格式，无法解析评审结果；"
            '请确认请求已显式发送 "stream": false。'
        )
    try:
        envelope = json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise LLMParseError("LLM 响应不是有效 JSON，无法解析评审结果。") from exc
    try:
        content = envelope["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError) as exc:
        raise LLMParseError("LLM 响应缺少 choices[0].message.content 字段。") from exc
    if not isinstance(content, str):
        raise LLMParseError("LLM 响应的 content 字段不是文本。")
    return _parse_content(content)


def _parse_content(content: str) -> ReviewResult:
    text = content.strip()
    if text.startswith("```"):
        parts = text.split("\n", 1)
        text = parts[1] if len(parts) > 1 else ""
        if text.rstrip().endswith("```"):
            text = text.rstrip()[:-3]
        text = text.strip()
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise LLMParseError("LLM 返回内容不是可解析的 JSON 评审结果。") from exc
    if not isinstance(data, dict):
        raise LLMParseError("LLM 返回的评审结果必须是 JSON 对象。")
    raw_findings = data.get("findings")
    if not isinstance(raw_findings, list):
        raise LLMParseError("LLM 返回的 findings 必须是数组。")
    findings = [_to_finding(item) for item in raw_findings]
    summary = data.get("summary")
    return ReviewResult(summary=summary if isinstance(summary, str) else "", findings=findings)


def _to_finding(item: object) -> Finding:
    if not isinstance(item, dict):
        raise LLMParseError("findings 数组中的每一项必须是 JSON 对象。")
    line = item.get("line")
    if isinstance(line, str) and line.strip().isdigit():
        line = int(line.strip())
    elif not isinstance(line, int) or isinstance(line, bool):
        line = None
    return Finding(
        title=_as_text(item.get("title")),
        file=_as_text(item.get("file")),
        line=line,
        symbol=_as_text(item.get("symbol")) or None,
        snippet=_as_text(item.get("snippet")),
        condition=_as_text(item.get("condition")),
        impact=_as_text(item.get("impact")),
    )


def _as_text(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value.strip()
    return str(value).strip()
