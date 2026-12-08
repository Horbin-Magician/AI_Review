"""Build the LLM messages that request a strict JSON review result."""

from __future__ import annotations

import re

from ai_review.diff_input import ParsedDiff

_BACKTICK_RUN_RE = re.compile(r"`+")

SYSTEM_PROMPT = (
    "你是一名资深代码评审工程师。你会收到一段 unified diff。"
    "只评审本次改动，重点检查改动是否破坏函数文档/注释中声明的业务约定、边界条件、"
    "错误处理或安全风险。请只输出一个 JSON 对象，不要输出任何其他文本。"
    'JSON 结构：{"summary": "一句话结论", "findings": ['
    '{"title": "简短标题", "file": "目标文件路径", "line": 新文件中的行号或 null, '
    '"symbol": "函数名或其他定位信息或 null", "snippet": "原样改动片段", '
    '"condition": "触发条件", "impact": "实际影响"}]}。没有问题时 findings 必须是空数组。'
)


def build_messages(diff: ParsedDiff) -> list[dict[str, str]]:
    """Return chat messages embedding the diff and a new-line index."""

    added_lines = [
        f"{file.path}:{line.number}: {line.text}" for file in diff.files for line in file.added
    ]
    line_index = "\n".join(added_lines) if added_lines else "（无新增行）"
    fence = _fence_for(diff.text)
    user_content = (
        "以下是本次改动的 unified diff：\n\n" + fence + "diff\n"
        f"{diff.text}\n" + fence + "\n\n"
        "新增行及新文件行号索引（填写 findings.line 时以此为准）：\n"
        f"{line_index}\n\n"
        "请按要求输出 JSON。"
    )
    return [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": user_content},
    ]


def _fence_for(text: str) -> str:
    longest = max((len(run) for run in _BACKTICK_RUN_RE.findall(text)), default=0)
    return "`" * max(3, longest + 1)
