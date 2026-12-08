"""Tests for review prompt assembly."""

from __future__ import annotations

from ai_review.diff_input import parse_diff
from ai_review.prompt import SYSTEM_PROMPT, build_messages

DIFF = (
    "--- a/shipping.py\n"
    "+++ b/shipping.py\n"
    "@@ -1,3 +1,3 @@\n"
    " x = 1\n"
    "-if amount >= 100:\n"
    "+if amount > 100:\n"
    " y = 2\n"
)


def test_messages_embed_diff_and_line_index() -> None:
    messages = build_messages(parse_diff(DIFF))

    assert [message["role"] for message in messages] == ["system", "user"]
    assert messages[0]["content"] == SYSTEM_PROMPT
    user = messages[1]["content"]
    assert "```diff" in user
    assert "+if amount > 100:" in user
    assert "shipping.py:2: if amount > 100:" in user


def test_system_prompt_requires_json_findings() -> None:
    assert "JSON" in SYSTEM_PROMPT
    for key in ("summary", "findings", "file", "line", "condition", "impact"):
        assert key in SYSTEM_PROMPT
