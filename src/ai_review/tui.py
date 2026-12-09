"""Chinese interactive menu that collects diffs from Git, files, or the bundled example."""

from __future__ import annotations

import subprocess
import sys
from importlib.resources import files
from pathlib import Path
from typing import Callable, TextIO

from ai_review.diff_input import EMPTY_INPUT_MESSAGE, parse_diff
from ai_review.errors import AiReviewError, InputError
from ai_review.llm_client import LLMClient
from ai_review.prompt import build_messages
from ai_review.report import render_report

MENU_TITLE = "请选择要评审的内容"
MENU_OPTIONS = [
    ("1", "当前仓库的全部改动（已暂存 + 未暂存）"),
    ("2", "仅已暂存的改动"),
    ("3", "选择已有的 .diff / .patch 文件"),
    ("4", "体验内置示例"),
    ("0", "退出"),
]
REPORT_NAME = "ai-review-report.md"
UNTRACKED_HINT = "提示：未跟踪的新文件需要先 git add 才会纳入评审。"
NO_CHANGES_MESSAGE = "所选范围没有可评审的改动，已返回菜单。"
USAGE_MESSAGE = (
    "用法：ai-review [diff 文件] [-o 报告路径]\n"
    "无参数运行时需在交互终端中使用菜单，例如：ai-review"
)

Reader = Callable[[str], str]


def _load_example() -> str:
    try:
        return files("ai_review").joinpath("data/change.diff").read_text(encoding="utf-8")
    except (FileNotFoundError, OSError) as exc:
        raise InputError("未找到随包分发的内置示例，请改用其他选项。") from exc


def _decode(raw: bytes, what: str) -> str:
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise InputError(f"{what}无法按 UTF-8 解码。") from exc


def _git(repo: Path, *args: str) -> str:
    try:
        result = subprocess.run(
            ["git", "--no-pager", "-c", "core.quotepath=false", *args],
            cwd=repo,
            capture_output=True,
        )
    except FileNotFoundError as exc:
        raise InputError("未找到 git 命令，请先安装 Git。") from exc
    except OSError as exc:
        raise InputError(f"执行 Git 命令失败：{exc}。") from exc
    if result.returncode != 0:
        detail = _decode(result.stderr, "Git 错误输出").strip() or f"退出码 {result.returncode}"
        raise InputError(f"Git 命令执行失败：{detail}。")
    return _decode(result.stdout, "Git 输出")


def _git_root(repo: Path) -> Path:
    try:
        top = _git(repo, "rev-parse", "--show-toplevel").strip()
    except InputError as exc:
        raise InputError(f"不是有效的 Git 仓库或 Git 不可用：{repo}。") from exc
    if not top:
        raise InputError(f"不是有效的 Git 仓库：{repo}。")
    return Path(top)


def _collect(repo: Path, staged_only: bool) -> tuple[str, list[str]]:
    scopes = [("--staged",)]
    if not staged_only:
        scopes.append(())
    diffs: list[str] = []
    names: list[str] = []
    for scope in scopes:
        text = _git(repo, "diff", *scope)
        if text.strip():
            diffs.append(text)
        for name in _git(repo, "diff", *scope, "--name-only").splitlines():
            if name.strip() and name not in names:
                names.append(name)
    return "\n".join(diffs), names


def _run_review(diff_text: str, report_path: Path, out: TextIO) -> None:
    if not diff_text.strip():
        raise InputError(EMPTY_INPUT_MESSAGE)
    diff = parse_diff(diff_text)
    if not diff.is_reviewable():
        raise InputError(EMPTY_INPUT_MESSAGE)
    client = LLMClient.from_env()
    report = render_report(client.review(build_messages(diff)), diff)
    out.write(report + "\n")
    try:
        report_path.write_text(report, encoding="utf-8")
    except OSError as exc:
        raise InputError(f"报告写入失败：{report_path}（{exc}）。") from exc
    out.write(f"报告已保存到 {report_path.resolve()}\n")


def _resolve_repository(raw: str, base: Path) -> Path:
    target = Path(raw.strip()).expanduser() if raw.strip() else base
    if not target.exists() or not target.is_dir():
        raise InputError(f"路径不存在或不是目录：{target}。")
    return _git_root(target)


def _menu_git_review(
    ask: Callable[[str], str], out: TextIO, base: Path, staged_only: bool
) -> None:
    repo = _resolve_repository(ask("请输入仓库路径（回车使用当前目录）："), base)
    diff_text, names = _collect(repo, staged_only)
    if not diff_text.strip():
        out.write(NO_CHANGES_MESSAGE + "\n")
        return
    out.write("本次将评审以下文件：\n")
    for name in names:
        out.write(f"  {name}\n")
    out.write(UNTRACKED_HINT + "\n")
    if ask("按回车开始评审：").strip():
        out.write("已取消本次评审。\n")
        return
    _run_review(diff_text, repo / REPORT_NAME, out)


def _menu_file_review(ask: Callable[[str], str], out: TextIO, base: Path) -> None:
    raw = ask("请输入 .diff / .patch 文件路径：").strip()
    if not raw:
        out.write("未输入文件路径，已返回菜单。\n")
        return
    path = Path(raw).expanduser()
    if not path.is_file():
        raise InputError(f"找不到输入文件：{raw}。")
    try:
        text = path.read_text(encoding="utf-8")
    except UnicodeDecodeError as exc:
        raise InputError(f"输入文件不是 UTF-8 文本：{raw}。") from exc
    except OSError as exc:
        raise InputError(f"无法读取输入文件：{raw}（{exc}）。") from exc
    _run_review(text, base / REPORT_NAME, out)


def _menu_example_review(out: TextIO, base: Path) -> None:
    _run_review(_load_example(), base / REPORT_NAME, out)


def _ask(reader: Reader, out: TextIO, prompt: str) -> str:
    out.write(prompt)
    out.flush()
    return reader(prompt)


def _print_menu(out: TextIO) -> None:
    out.write(MENU_TITLE + "\n")
    for key, label in MENU_OPTIONS:
        out.write(f"  {key}  {label}\n")


def run_menu(
    reader: Reader | None = None,
    out: TextIO | None = None,
    err: TextIO | None = None,
    cwd: Path | None = None,
) -> int:
    out = out or sys.stdout
    err = err or sys.stderr
    read: Reader = reader or (lambda _prompt: input(""))
    base = cwd or Path.cwd()

    while True:
        _print_menu(out)
        try:
            choice = _ask(read, out, "请输入选项：").strip()
        except EOFError:
            out.write("\n")
            return 0
        if choice == "0":
            return 0
        try:
            if choice == "1":
                _menu_git_review(lambda p: _ask(read, out, p), out, base, staged_only=False)
            elif choice == "2":
                _menu_git_review(lambda p: _ask(read, out, p), out, base, staged_only=True)
            elif choice == "3":
                _menu_file_review(lambda p: _ask(read, out, p), out, base)
            elif choice == "4":
                _menu_example_review(out, base)
            else:
                out.write("无效选项，请输入 0/1/2/3/4。\n")
        except AiReviewError as exc:
            err.write(f"评审失败：{exc}\n")
