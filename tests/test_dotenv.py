"""Tests for the zero-dependency .env loader."""

from __future__ import annotations

from pathlib import Path

import pytest

from ai_review.dotenv import load_dotenv, parse_dotenv


def test_parses_basic_pairs() -> None:
    assert parse_dotenv("A=1\nB=two\n") == {"A": "1", "B": "two"}


def test_skips_blank_lines_and_comments() -> None:
    text = "# comment\n\n   # indented comment\nA=1\n"

    assert parse_dotenv(text) == {"A": "1"}


def test_supports_export_prefix() -> None:
    assert parse_dotenv("export A=1\nexport  B = 2\n") == {"A": "1", "B": "2"}


@pytest.mark.parametrize(
    ("line", "expected"),
    [
        ('A="quoted value"', "quoted value"),
        ("A='single quoted'", "single quoted"),
        ('A="value # not a comment"', "value # not a comment"),
        ('A=""', ""),
    ],
)
def test_matching_quotes_are_stripped(line: str, expected: str) -> None:
    assert parse_dotenv(line) == {"A": expected}


def test_inline_comment_is_trimmed_on_unquoted_value() -> None:
    assert parse_dotenv("A=value # comment") == {"A": "value"}


@pytest.mark.parametrize(
    ("line", "expected"),
    [
        ('A="v" # c', "v"),
        ("A='v' # c", "v"),
        ('export A="v" # c', "v"),
        ('A="v"    # trailing comment', "v"),
    ],
)
def test_quoted_value_with_trailing_comment_strips_quotes(line: str, expected: str) -> None:
    assert parse_dotenv(line) == {"A": expected}


def test_quoted_value_keeps_inner_hash_before_trailing_comment() -> None:
    assert parse_dotenv('A="v # inner" # outer') == {"A": "v # inner"}


def test_export_prefix_accepts_tab_separator() -> None:
    assert parse_dotenv("export\tA=1\n") == {"A": "1"}


def test_key_with_inner_whitespace_is_skipped() -> None:
    assert parse_dotenv("A B=1\nC=2\n") == {"C": "2"}


def test_value_may_contain_equals_sign() -> None:
    assert parse_dotenv("A=a=b=c") == {"A": "a=b=c"}


def test_lines_without_equals_are_skipped() -> None:
    assert parse_dotenv("not a pair\nA=1\n") == {"A": "1"}


def test_empty_key_is_skipped() -> None:
    assert parse_dotenv("=value\nA=1\n") == {"A": "1"}


def test_duplicate_key_last_wins() -> None:
    assert parse_dotenv("A=1\nA=2\n") == {"A": "2"}


def test_load_dotenv_reads_bom_and_crlf(tmp_path: Path) -> None:
    path = tmp_path / ".env"
    path.write_bytes(b"\xef\xbb\xbfA=1\r\nB=2\r\n")

    assert load_dotenv(path) == {"A": "1", "B": "2"}


def test_missing_file_returns_empty(tmp_path: Path) -> None:
    assert load_dotenv(tmp_path / "absent.env") == {}


def test_unreadable_file_is_skipped(tmp_path: Path) -> None:
    directory = tmp_path / ".env"
    directory.mkdir()

    assert load_dotenv(directory) == {}


def test_non_utf8_file_is_skipped(tmp_path: Path) -> None:
    path = tmp_path / ".env"
    path.write_bytes(b"\xff\xfeA=1")

    assert load_dotenv(path) == {}


def test_default_path_is_dotenv_in_cwd(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".env").write_text("A=1\n", encoding="utf-8")

    assert load_dotenv() == {"A": "1"}
