"""Verify the bundled example diffs match the acceptance scenario."""

from __future__ import annotations

from pathlib import Path

from ai_review.diff_input import parse_diff

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


def _added_lines(name: str) -> list[str]:
    diff = parse_diff((EXAMPLES / name).read_text(encoding="utf-8"))
    assert len(diff.files) == 1
    assert diff.files[0].path == "shipping.py"
    return [line.text for line in diff.files[0].added]


def test_change_diff_changes_boundary_and_keeps_contract() -> None:
    text = (EXAMPLES / "change.diff").read_text(encoding="utf-8")
    added = _added_lines("change.diff")

    assert "    if amount > 100:" in added
    assert "    if amount >= 100:" not in added
    assert ">= 100" in text


def test_fixed_diff_only_touches_comment() -> None:
    added = _added_lines("fixed.diff")

    assert added == ['    """Business contract: orders with amount >= 100 (inclusive) ship free."""']
    assert all("if amount" not in line for line in added)


def test_empty_diff_is_empty() -> None:
    path = EXAMPLES / "empty.diff"
    text = path.read_text(encoding="utf-8")

    assert path.is_file()
    assert text.strip() == ""
    assert not parse_diff(text).is_reviewable()
