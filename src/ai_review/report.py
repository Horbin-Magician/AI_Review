"""Render a human-readable Markdown review report."""

from __future__ import annotations

from ai_review.diff_input import FileChanges, ParsedDiff
from ai_review.llm_client import Finding, ReviewResult


def render_report(result: ReviewResult, diff: ParsedDiff) -> str:
    """Render findings as Markdown, filling missing locators from the diff."""

    if not result.findings:
        return "# AI 代码评审报告\n\n结论：本次未发现问题。\n"

    lines = ["# AI 代码评审报告", ""]
    summary = result.summary or "请逐条核对以下问题。"
    lines.append(f"结论：发现 {len(result.findings)} 个问题。{summary}")
    lines.append("")
    for index, finding in enumerate(result.findings, start=1):
        path, line, snippet, symbol = _locate(diff, finding)
        lines.append(f"## 发现 {index}：{finding.title or '未命名问题'}")
        lines.append("")
        lines.append(f"- 文件：{path or finding.file or '-'}")
        lines.append(f"- 行号：{line if line is not None else '-'}")
        lines.append(f"- 函数或位置：{symbol or finding.symbol or '-'}")
        lines.append(f"- 代码片段：{_inline_code(snippet)}")
        lines.append(f"- 触发条件：{finding.condition or '-'}")
        lines.append(f"- 影响：{finding.impact or '-'}")
        lines.append("")
    return "\n".join(lines)


def _normalize_path(path: str) -> str:
    cleaned = path.strip()
    for prefix in ("a/", "b/"):
        if cleaned.startswith(prefix):
            return cleaned[2:]
    return cleaned


def _locate(diff: ParsedDiff, finding: Finding) -> tuple[str, int | None, str, str]:
    path = _normalize_path(finding.file)
    matched = None
    for candidate in diff.files:
        if _normalize_path(candidate.path) == path:
            matched = candidate
            break
    if matched is None:
        return path or finding.file, finding.line, finding.snippet, finding.symbol or ""

    if not path:
        path = _normalize_path(matched.path)
    line = finding.line if finding.line is not None else matched.first_added_line()
    snippet = finding.snippet
    if not snippet:
        for added in matched.added:
            if added.number == line:
                snippet = added.text.strip()
                break
        else:
            if matched.added:
                snippet = matched.added[0].text.strip()
    symbol = finding.symbol or _hunk_context_for(matched, line)
    return path, line, snippet, symbol or ""


def _hunk_context_for(matched: FileChanges, line: int | None) -> str:
    for added in matched.added:
        if added.number == line:
            return added.hunk_context
    if matched.added:
        return matched.added[0].hunk_context
    return matched.hunk_context


def _inline_code(text: str) -> str:
    cleaned = text.strip().replace("`", "'")
    return f"`{cleaned}`" if cleaned else "-"
