"""End-to-end CLI tests using a local stub LLM gateway."""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from ai_review.cli import main
from ai_review.diff_input import parse_diff

ROOT = Path(__file__).resolve().parents[1]
CHANGE_DIFF = ROOT / "examples" / "change.diff"
LLM_ENV_NAMES = (
    "AI_REVIEW_LLM_API_KEY",
    "AI_REVIEW_LLM_BASE_URL",
    "AI_REVIEW_LLM_MODEL",
    "AI_REVIEW_LLM_TIMEOUT",
)


def _clear_llm_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in LLM_ENV_NAMES:
        monkeypatch.delenv(name, raising=False)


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


def test_cli_reviews_with_only_dotenv_config(
    tmp_path, stub_llm, capsys, monkeypatch
) -> None:
    base_url = os.environ["AI_REVIEW_LLM_BASE_URL"]
    _clear_llm_env(monkeypatch)
    (tmp_path / ".env").write_text(
        "AI_REVIEW_LLM_API_KEY=dotenv-key\n"
        f"AI_REVIEW_LLM_BASE_URL={base_url}\n"
        "AI_REVIEW_LLM_MODEL=dotenv-model\n",
        encoding="utf-8",
    )
    report_path = tmp_path / "report.md"

    code = main([str(CHANGE_DIFF), "-o", str(report_path)])

    assert code == 0
    assert report_path.is_file()
    assert len(stub_llm.requests) == 1
    request = stub_llm.requests[0]
    assert request["body"]["model"] == "dotenv-model"
    headers = {key.lower(): value for key, value in request["headers"].items()}
    assert headers["authorization"] == "Bearer dotenv-key"


def test_unreadable_dotenv_falls_back_to_environment(tmp_path, stub_llm) -> None:
    (tmp_path / ".env").mkdir()
    report_path = tmp_path / "report.md"

    code = main([str(CHANGE_DIFF), "-o", str(report_path)])

    assert code == 0
    assert report_path.is_file()
    assert len(stub_llm.requests) == 1


def test_missing_config_without_dotenv_exits_3(tmp_path, capsys, monkeypatch) -> None:
    _clear_llm_env(monkeypatch)

    code = main([str(CHANGE_DIFF)])

    assert code == 3
    assert "AI_REVIEW_LLM_API_KEY" in capsys.readouterr().err


def test_empty_diff_needs_no_config_without_dotenv(tmp_path, capsys, monkeypatch) -> None:
    _clear_llm_env(monkeypatch)

    code = main([str(CHANGE_DIFF.with_name("empty.diff"))])

    assert code == 2
    assert "没有可评审的代码改动" in capsys.readouterr().err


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


def test_sse_response_exits_4_without_report(tmp_path, stub_llm, capsys) -> None:
    stub_llm.raw_body = b'data: {"choices": []}\n\ndata: [DONE]\n\n'
    stub_llm.content_type = "text/event-stream"
    report_path = tmp_path / "report.md"

    code = main([str(CHANGE_DIFF), "-o", str(report_path)])

    captured = capsys.readouterr()
    assert code == 4
    assert "SSE" in captured.err
    assert "本次未发现问题" not in captured.out
    assert not report_path.exists()


def test_non_utf8_input_exits_2(tmp_path, stub_llm, capsys) -> None:
    path = tmp_path / "bad.diff"
    path.write_bytes(b"\xff\xfe\x00bad")
    report_path = tmp_path / "report.md"

    code = main([str(path), "-o", str(report_path)])

    captured = capsys.readouterr()
    assert code == 2
    assert "UTF-8" in captured.err
    assert not report_path.exists()
    assert stub_llm.requests == []


def test_report_write_failure_exits_1(tmp_path, stub_llm, capsys) -> None:
    diff_path = _write(tmp_path, CHANGE_DIFF.read_text(encoding="utf-8"))
    report_path = tmp_path / "missing" / "report.md"

    code = main([str(diff_path), "-o", str(report_path)])

    captured = capsys.readouterr()
    assert code == 1
    assert "报告写入失败" in captured.err
    assert not report_path.exists()


def test_forbidden_exits_4_without_report(tmp_path, stub_llm, capsys) -> None:
    stub_llm.status = 403
    report_path = tmp_path / "report.md"

    code = main([str(CHANGE_DIFF), "-o", str(report_path)])

    captured = capsys.readouterr()
    assert code == 4
    assert "鉴权失败" in captured.err
    assert not report_path.exists()


def test_invalid_base_url_exits_4(tmp_path, stub_llm, capsys, monkeypatch) -> None:
    monkeypatch.setenv("AI_REVIEW_LLM_BASE_URL", "not-a-url")
    report_path = tmp_path / "report.md"

    code = main([str(CHANGE_DIFF), "-o", str(report_path)])

    captured = capsys.readouterr()
    assert code == 4
    assert "AI_REVIEW_LLM_BASE_URL" in captured.err
    assert "Traceback" not in captured.err
    assert not report_path.exists()
    assert stub_llm.requests == []


def test_non_positive_timeout_exits_3(tmp_path, stub_llm, capsys, monkeypatch) -> None:
    monkeypatch.setenv("AI_REVIEW_LLM_TIMEOUT", "-5")
    report_path = tmp_path / "report.md"

    code = main([str(CHANGE_DIFF), "-o", str(report_path)])

    captured = capsys.readouterr()
    assert code == 3
    assert "AI_REVIEW_LLM_TIMEOUT" in captured.err
    assert not report_path.exists()
    assert stub_llm.requests == []
