"""Tests for report rendering, including locator fallbacks."""

from __future__ import annotations

from ai_review.diff_input import parse_diff
from ai_review.llm_client import Finding, ReviewResult
from ai_review.report import render_report

DIFF = parse_diff(
    "--- a/shipping.py\n"
    "+++ b/shipping.py\n"
    "@@ -1,3 +1,3 @@ def shipping_fee(amount):\n"
    " def shipping_fee(amount):\n"
    "-    if amount >= 100:\n"
    "+    if amount > 100:\n"
    "     return 0\n"
)


def test_no_findings_states_success_explicitly() -> None:
    report = render_report(ReviewResult(summary="", findings=[]), DIFF)

    assert "本次未发现问题" in report
    assert "发现 0 个问题" not in report


def test_findings_render_all_fields() -> None:
    finding = Finding(
        title="边界遗漏",
        file="shipping.py",
        line=3,
        symbol="shipping_fee",
        snippet="if amount > 100:",
        condition="金额恰好为 100",
        impact="被收取运费",
    )

    report = render_report(ReviewResult(summary="发现边界问题", findings=[finding]), DIFF)

    assert "发现 1 个问题" in report
    assert "## 发现 1：边界遗漏" in report
    assert "- 文件：shipping.py" in report
    assert "- 行号：3" in report
    assert "- 函数或位置：shipping_fee" in report
    assert "触发条件：金额恰好为 100" in report
    assert "影响：被收取运费" in report


def test_missing_locator_falls_back_to_diff() -> None:
    finding = Finding(title="边界遗漏", file="b/shipping.py")

    report = render_report(ReviewResult(findings=[finding]), DIFF)

    assert "- 文件：shipping.py" in report
    assert "- 行号：2" in report
    assert "`if amount > 100:`" in report
    assert "shipping_fee(amount)" in report


def test_finding_for_unknown_file_keeps_original_values() -> None:
    finding = Finding(title="其他问题", file="other.py", line=7, snippet="x = 7")

    report = render_report(ReviewResult(findings=[finding]), DIFF)

    assert "- 文件：other.py" in report
    assert "- 行号：7" in report
    assert "`x = 7`" in report


def test_backticks_in_snippet_are_sanitized() -> None:
    finding = Finding(title="反引号", file="shipping.py", line=3, snippet="a `b` c")

    report = render_report(ReviewResult(findings=[finding]), DIFF)

    assert "`a 'b' c`" in report


MULTI_HUNK = parse_diff(
    "--- a/app.py\n"
    "+++ b/app.py\n"
    "@@ -1,2 +1,2 @@ def is_free(amount):\n"
    " first\n"
    "-old\n"
    "+new\n"
    "@@ -20,2 +20,3 @@ def other_fn():\n"
    " a\n"
    "+inserted\n"
    " b\n"
)


def test_multi_hunk_finding_uses_its_own_hunk_context() -> None:
    finding = Finding(title="边界遗漏", file="app.py", line=2)

    report = render_report(ReviewResult(findings=[finding]), MULTI_HUNK)

    assert "def is_free(amount):" in report
    assert "def other_fn():" not in report


def test_second_hunk_finding_uses_second_hunk_context() -> None:
    finding = Finding(title="新增逻辑", file="app.py", line=21)

    report = render_report(ReviewResult(findings=[finding]), MULTI_HUNK)

    assert "def other_fn():" in report
    assert "def is_free(amount):" not in report
