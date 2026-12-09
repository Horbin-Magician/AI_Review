"""Shared fixtures: a local stub LLM gateway so tests never touch the network."""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest


@pytest.fixture(autouse=True)
def _isolated_cwd(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep tests away from any developer-local .env in the repository root."""

    monkeypatch.chdir(tmp_path)


class StubState:
    """Mutable stub behavior and captured requests."""

    def __init__(self) -> None:
        self.requests: list[dict] = []
        self.status = 200
        self.raw_body: bytes | None = None
        self.content_type = "application/json"
        self.content = json.dumps(
            {
                "summary": "发现边界缺陷",
                "findings": [
                    {
                        "title": "免运费条件遗漏金额恰好为 100 的订单",
                        "file": "shipping.py",
                        "line": 3,
                        "symbol": "shipping_fee",
                        "snippet": "    if amount > 100:",
                        "condition": "订单金额恰好为 100",
                        "impact": "原本免运费，现在会被收取运费",
                    }
                ],
            }
        )

    def envelope(self) -> dict:
        if self.status >= 400:
            return {"error": {"message": "stub error", "type": "invalid_request_error"}}
        return {"choices": [{"message": {"content": self.content}}]}


@pytest.fixture()
def stub_llm(monkeypatch: pytest.MonkeyPatch) -> StubState:
    """Run a stub OpenAI-compatible gateway and point the tool at it."""

    state = StubState()

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:  # noqa: N802 - BaseHTTPRequestHandler API
            length = int(self.headers.get("Content-Length", "0"))
            body = self.rfile.read(length).decode("utf-8")
            state.requests.append({"body": json.loads(body), "headers": dict(self.headers)})
            if state.raw_body is not None:
                payload = state.raw_body
            else:
                payload = json.dumps(state.envelope()).encode("utf-8")
            self.send_response(state.status)
            self.send_header("Content-Type", state.content_type)
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def log_message(self, *args: object) -> None:
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    monkeypatch.setenv("AI_REVIEW_LLM_API_KEY", "test-key")
    monkeypatch.setenv("AI_REVIEW_LLM_BASE_URL", f"http://127.0.0.1:{server.server_port}/v1")
    monkeypatch.setenv("AI_REVIEW_LLM_MODEL", "stub-model")
    try:
        yield state
    finally:
        server.shutdown()
        server.server_close()
