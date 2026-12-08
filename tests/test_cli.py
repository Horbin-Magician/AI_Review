"""End-to-end CLI tests using a local stub LLM gateway."""

from __future__ import annotations

import json
from pathlib import Path

from ai_review.cli import main
from ai_review.diff_input import parse_diff

ROOT = Path(__file__).resolve().parents[1]
CHANGE_DIFF = ROOT / "examples" / "change.diff"


def _write(tmp_path: Path, content: str) -> Path:
    path = tmp_path / "input.diff"
    path.write_text(content, encoding="utf-8")
    return path


def test_empty_diff_exits_2_without_calling_llm(tmp_path, stub_llm, capsys) -> None:
    code = main([str(CHANGE_DIFF.with_name("empty.diff"))])

    captured = capsys.readouterr()
    assert code == 2
    assert "没有可评审的代码改动" in captured.err
    assert stub_llm.requests == []


def test_whitespace_only_diff_is_rejected(tmp_path, stub_llm, capsys) -> None:
    path = _write(tmp_path, "  \n\t\n")

    code = main([str(path)])

    assert code == 2
    assert "没有可评审的代码改动" in capsys.readouterr().err
    assert stub_llm.requests == []


def test_non_diff_text_is_rejected(tmp_path, stub_llm, capsys) -> None:
    path = _write(tmp_path, "hello world\n")

    code = main([str(path)])

    assert code == 2
    assert stub_llm.requests == []


def test_missing_file_exits_2(tmp_path, stub_llm, capsys) -> None:
    code = main([str(tmp_path / "absent.diff")])

    captured = capsys.readouterr()
    assert code == 2
    assert "找不到输入文件" in captured.err
    assert stub_llm.requests == []


def test_success_prints_and_saves_report(tmp_path, stub_llm, capsys) -> None:
    report_path = tmp_path / "report.md"

    code = main([str(CHANGE_DIFF), "-o", str(report_path)])

    captured = capsys.readouterr()
    assert code == 0
    assert "发现 1 个问题" in captured.out
    assert "金额恰好为 100" in captured.out
    assert report_path.is_file()
    content = report_path.read_text(encoding="utf-8")
    assert content in captured.out
    assert "报告已保存到" in captured.err
    assert len(stub_llm.requests) == 1
    assert stub_llm.requests[0]["body"]["messages"][1]["content"].count("shipping.py") >= 1


def test_no_findings_exits_0(tmp_path, stub_llm, capsys) -> None:
    stub_llm.content = json.dumps({"summary": "", "findings": []})
    report_path = tmp_path / "report.md"

    code = main([str(CHANGE_DIFF), "-o", str(report_path)])

    captured = capsys.readouterr()
    assert code == 0
    assert "本次未发现问题" in captured.out
    assert "本次未发现问题" in report_path.read_text(encoding="utf-8")


def test_auth_failure_exits_4_without_misleading_report(tmp_path, stub_llm, capsys) -> None:
    stub_llm.status = 401
    report_path = tmp_path / "report.md"

    code = main([str(CHANGE_DIFF), "-o", str(report_path)])

    captured = capsys.readouterr()
    assert code == 4
    assert "鉴权失败" in captured.err
    assert "本次未发现问题" not in captured.out
    assert not report_path.exists()


def test_missing_config_exits_3(tmp_path, stub_llm, capsys, monkeypatch) -> None:
    monkeypatch.delenv("AI_REVIEW_LLM_API_KEY")

    code = main([str(CHANGE_DIFF)])

    captured = capsys.readouterr()
    assert code == 3
    assert "AI_REVIEW_LLM_API_KEY" in captured.err


def test_unparseable_llm_content_exits_4(tmp_path, stub_llm, capsys) -> None:
    stub_llm.content = "这不是 JSON"

    code = main([str(CHANGE_DIFF)])

    captured = capsys.readouterr()
    assert code == 4
    assert "JSON" in captured.err
    assert "本次未发现问题" not in captured.out


def test_example_diff_parses_to_expected_line() -> None:
    diff = parse_diff(CHANGE_DIFF.read_text(encoding="utf-8"))

    assert [(line.number, line.text) for line in diff.files[0].added] == [
        (3, "    if amount > 100:")
    ]
