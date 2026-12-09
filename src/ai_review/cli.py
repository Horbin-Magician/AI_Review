"""Command line entry point for ai-review."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from ai_review.diff_input import EMPTY_INPUT_MESSAGE, parse_diff
from ai_review.errors import AiReviewError, InputError
from ai_review.llm_client import LLMClient
from ai_review.prompt import build_messages
from ai_review.report import render_report
from ai_review.tui import USAGE_MESSAGE, run_menu

DEFAULT_REPORT_PATH = "ai-review-report.md"


def _read_diff(path: str) -> str:
    target = Path(path)
    if not target.is_file():
        raise InputError(f"找不到输入文件：{path}。请传入一个 unified diff/patch 文件。")
    try:
        return target.read_text(encoding="utf-8")
    except UnicodeDecodeError as exc:
        raise InputError(f"输入文件不是 UTF-8 文本：{path}。") from exc
    except OSError as exc:
        raise InputError(f"无法读取输入文件：{path}（{exc}）。") from exc


def main(argv: list[str] | None = None) -> int:
    """Run the CLI and return the process exit code."""

    parser = argparse.ArgumentParser(
        prog="ai-review",
        description="读取 unified diff/patch 文件，调用外部 LLM 生成可定位的代码评审报告。",
    )
    parser.add_argument(
        "diff_file",
        nargs="?",
        default=None,
        help="unified diff / patch 文件路径；省略时在交互终端中显示中文菜单",
    )
    parser.add_argument(
        "-o",
        "--output",
        default=DEFAULT_REPORT_PATH,
        help=f"报告保存路径（默认 {DEFAULT_REPORT_PATH}）",
    )
    args = parser.parse_args(argv)

    if args.diff_file is None:
        if not sys.stdin.isatty():
            print(USAGE_MESSAGE, file=sys.stderr)
            return 2
        return run_menu()

    try:
        text = _read_diff(args.diff_file)
        if not text.strip():
            raise InputError(EMPTY_INPUT_MESSAGE)
        diff = parse_diff(text)
        if not diff.is_reviewable():
            raise InputError(EMPTY_INPUT_MESSAGE)
        client = LLMClient.from_env()
        result = client.review(build_messages(diff))
        report = render_report(result, diff)
    except AiReviewError as exc:
        print(f"评审失败：{exc}", file=sys.stderr)
        return exc.exit_code

    print(report)
    try:
        Path(args.output).write_text(report, encoding="utf-8")
    except OSError as exc:
        print(f"评审完成，但报告写入失败：{args.output}（{exc}）", file=sys.stderr)
        return 1
    print(f"报告已保存到 {args.output}", file=sys.stderr)
    return 0


def main_entry() -> None:
    sys.exit(main())


if __name__ == "__main__":
    main_entry()
