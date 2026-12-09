"""Interactive menu tests: injected input/output, stub LLM, temp git repos."""

from __future__ import annotations

import io
import subprocess
import sys
from importlib.resources import files
from pathlib import Path

from ai_review.cli import main
from ai_review.tui import MENU_TITLE, run_menu

ROOT = Path(__file__).resolve().parents[1]
CHANGE_DIFF = ROOT / "examples" / "change.diff"
EMPTY_DIFF = ROOT / "examples" / "empty.diff"


class Reader:
    """Feed scripted lines to the menu; raise EOFError when exhausted."""

    def __init__(self, lines: list[str]) -> None:
        self._lines = list(lines)

    def __call__(self, prompt: str) -> str:
        if not self._lines:
            raise EOFError
        return self._lines.pop(0)


def _run(lines: list[str], cwd: Path) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    code = run_menu(reader=Reader(lines), out=out, err=err, cwd=cwd)
    return code, out.getvalue(), err.getvalue()


def _git(repo: Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True)


def _make_repo(path: Path, files_map: dict[str, str]) -> Path:
    path.mkdir()
    _git(path, "init", "-q")
    _git(path, "config", "user.name", "tester")
    _git(path, "config", "user.email", "tester@example.com")
    _git(path, "config", "core.autocrlf", "false")
    for name, content in files_map.items():
        (path / name).write_text(content, encoding="utf-8", newline="\n")
    _git(path, "add", "-A")
    _git(path, "commit", "-q", "-m", "init")
    return path


def _prompt_text(stub) -> str:
    return stub.requests[0]["body"]["messages"][1]["content"]


def test_menu_shows_title_and_options_and_zero_exits(tmp_path: Path) -> None:
    code, out, _ = _run(["0"], tmp_path)

    assert code == 0
    assert MENU_TITLE in out
    for option in [
        "当前仓库的全部改动",
        "仅已暂存的改动",
        "选择已有的 .diff / .patch 文件",
        "体验内置示例",
        "退出",
    ]:
        assert option in out


def test_invalid_choice_reprompts_menu(tmp_path: Path) -> None:
    code, out, _ = _run(["9", "0"], tmp_path)

    assert code == 0
    assert "无效选项" in out
    assert out.count(MENU_TITLE) == 2


def test_option1_reviews_staged_and_unstaged(tmp_path: Path, stub_llm) -> None:
    repo = _make_repo(
        tmp_path / "repo", {"a.py": "value = 1\n", "b.py": "value = 1\n"}
    )
    (repo / "a.py").write_text("value = 2  # STAGED_MARKER\n", encoding="utf-8", newline="\n")
    _git(repo, "add", "a.py")
    (repo / "b.py").write_text("value = 2  # UNSTAGED_MARKER\n", encoding="utf-8", newline="\n")

    code, out, _ = _run(["1", "", "", "0"], repo)

    assert code == 0
    assert len(stub_llm.requests) == 1
    prompt = _prompt_text(stub_llm)
    assert "STAGED_MARKER" in prompt
    assert "UNSTAGED_MARKER" in prompt
    assert "a.py" in out and "b.py" in out
    assert "git add" in out
    assert (repo / "ai-review-report.md").is_file()


def test_option2_reviews_only_staged(tmp_path: Path, stub_llm) -> None:
    repo = _make_repo(
        tmp_path / "repo", {"a.py": "value = 1\n", "b.py": "value = 1\n"}
    )
    (repo / "a.py").write_text("value = 2  # STAGED_MARKER\n", encoding="utf-8", newline="\n")
    _git(repo, "add", "a.py")
    (repo / "b.py").write_text("value = 2  # UNSTAGED_MARKER\n", encoding="utf-8", newline="\n")

    code, _, _ = _run(["2", "", "", "0"], repo)

    assert code == 0
    assert len(stub_llm.requests) == 1
    prompt = _prompt_text(stub_llm)
    assert "STAGED_MARKER" in prompt
    assert "UNSTAGED_MARKER" not in prompt


def test_untracked_file_needs_git_add(tmp_path: Path, stub_llm) -> None:
    repo = _make_repo(tmp_path / "repo", {"a.py": "value = 1\n"})
    (repo / "a.py").write_text("value = 2\n", encoding="utf-8", newline="\n")
    (repo / "new.py").write_text("UNTRACKED_MARKER = 1\n", encoding="utf-8", newline="\n")

    code, out, _ = _run(["1", "", "", "0"], repo)

    assert code == 0
    assert "git add" in out
    assert "UNTRACKED_MARKER" not in _prompt_text(stub_llm)

    _git(repo, "add", "new.py")
    code, _, _ = _run(["1", "", "", "0"], repo)

    assert code == 0
    assert len(stub_llm.requests) == 2
    assert "UNTRACKED_MARKER" in stub_llm.requests[1]["body"]["messages"][1]["content"]


def test_no_changes_returns_to_menu_without_llm(tmp_path: Path, stub_llm) -> None:
    repo = _make_repo(tmp_path / "repo", {"a.py": "value = 1\n"})

    code, out, _ = _run(["1", "", "0"], repo)

    assert code == 0
    assert stub_llm.requests == []
    assert "没有可评审的改动" in out
    assert not (repo / "ai-review-report.md").exists()
    assert out.count(MENU_TITLE) == 2


def test_option2_without_staged_changes_returns_to_menu(tmp_path: Path, stub_llm) -> None:
    repo = _make_repo(tmp_path / "repo", {"a.py": "value = 1\n"})
    (repo / "a.py").write_text("value = 2\n", encoding="utf-8", newline="\n")

    code, out, _ = _run(["2", "", "0"], repo)

    assert code == 0
    assert stub_llm.requests == []
    assert "没有可评审的改动" in out


def test_option3_valid_file_reviews_with_absolute_report_path(
    tmp_path: Path, stub_llm
) -> None:
    code, out, _ = _run(["3", str(CHANGE_DIFF), "0"], tmp_path)

    assert code == 0
    assert len(stub_llm.requests) == 1
    report = tmp_path / "ai-review-report.md"
    assert report.is_file()
    assert report.read_text(encoding="utf-8") in out
    assert str(report.resolve()) in out


def test_option3_missing_file_returns_to_menu(tmp_path: Path, stub_llm) -> None:
    code, out, err = _run(["3", str(tmp_path / "absent.diff"), "0"], tmp_path)

    assert code == 0
    assert stub_llm.requests == []
    assert "找不到" in out + err
    assert "Traceback" not in out + err
    assert out.count(MENU_TITLE) == 2


def test_option3_empty_file_returns_to_menu(tmp_path: Path, stub_llm) -> None:
    code, out, err = _run(["3", str(EMPTY_DIFF), "0"], tmp_path)

    assert code == 0
    assert stub_llm.requests == []
    assert "没有可评审的代码改动" in out + err
    assert not (tmp_path / "ai-review-report.md").exists()


def test_option4_loads_bundled_example(tmp_path: Path, stub_llm) -> None:
    code, out, _ = _run(["4", "0"], tmp_path)

    assert code == 0
    assert len(stub_llm.requests) == 1
    assert "shipping.py" in _prompt_text(stub_llm)
    report = tmp_path / "ai-review-report.md"
    assert report.is_file()
    assert report.read_text(encoding="utf-8") in out
    assert str(report.resolve()) in out


def test_bundled_example_matches_examples_dir() -> None:
    bundled = files("ai_review").joinpath("data/change.diff").read_text(encoding="utf-8")

    assert bundled == CHANGE_DIFF.read_text(encoding="utf-8")


def test_multiple_reviews_then_exit(tmp_path: Path, stub_llm) -> None:
    code, out, _ = _run(["4", "4", "0"], tmp_path)

    assert code == 0
    assert len(stub_llm.requests) == 2
    assert out.count(MENU_TITLE) == 3


def test_menu_review_failure_returns_to_menu(tmp_path: Path, stub_llm) -> None:
    stub_llm.status = 401

    code, out, err = _run(["4", "0"], tmp_path)

    assert code == 0
    assert "评审失败" in out + err
    assert not (tmp_path / "ai-review-report.md").exists()
    assert out.count(MENU_TITLE) == 2


def test_non_git_directory_returns_to_menu(tmp_path: Path, stub_llm) -> None:
    plain = tmp_path / "plain"
    plain.mkdir()

    code, out, err = _run(["1", str(plain), "0"], tmp_path)

    assert code == 0
    assert stub_llm.requests == []
    assert "不是有效的 Git 仓库" in out + err
    assert "Traceback" not in out + err
    assert out.count(MENU_TITLE) == 2


class _FakeStdin:
    def __init__(self, tty: bool) -> None:
        self._tty = tty

    def isatty(self) -> bool:
        return self._tty

    def readline(self) -> str:
        return ""


def test_main_without_args_non_tty_prints_usage_and_exits_2(monkeypatch, capsys) -> None:
    monkeypatch.setattr(sys, "stdin", _FakeStdin(tty=False))

    code = main([])

    captured = capsys.readouterr()
    assert code == 2
    assert "用法" in captured.err
    assert MENU_TITLE not in captured.out


def test_main_without_args_tty_runs_menu(monkeypatch, capsys) -> None:
    monkeypatch.setattr(sys, "stdin", _FakeStdin(tty=True))
    monkeypatch.setattr("builtins.input", lambda _prompt="": "0")

    code = main([])

    captured = capsys.readouterr()
    assert code == 0
    assert MENU_TITLE in captured.out


def test_zero_commit_repository_reviews_staged_changes(tmp_path: Path, stub_llm) -> None:
    repo = tmp_path / "fresh"
    repo.mkdir()
    _git(repo, "init", "-q")
    _git(repo, "config", "user.name", "tester")
    _git(repo, "config", "user.email", "tester@example.com")
    _git(repo, "config", "core.autocrlf", "false")
    (repo / "a.py").write_text("ZERO_COMMIT_MARKER = 1\n", encoding="utf-8", newline="\n")
    _git(repo, "add", "a.py")

    code, out, err = _run(["1", "", "", "0"], repo)

    assert code == 0
    assert len(stub_llm.requests) == 1
    assert "ZERO_COMMIT_MARKER" in _prompt_text(stub_llm)
    assert "Traceback" not in out + err
