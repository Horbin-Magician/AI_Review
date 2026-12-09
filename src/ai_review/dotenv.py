"""Minimal .env reader so LLM credentials may live in a git-ignored file."""

from __future__ import annotations

import re
from pathlib import Path

DEFAULT_ENV_FILE = ".env"
_INLINE_COMMENT = re.compile(r"(?:^|\s+)#.*$")


def parse_dotenv(text: str) -> dict[str, str]:
    """Parse KEY=VALUE lines, skipping blanks, comments, and malformed entries."""

    values: dict[str, str] = {}
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[len("export ") :].lstrip()
        key, separator, value = line.partition("=")
        key = key.strip()
        if not separator or not key or any(char.isspace() for char in key):
            continue
        values[key] = _parse_value(value.strip())
    return values


def _parse_value(value: str) -> str:
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
        return value[1:-1]
    return _INLINE_COMMENT.sub("", value).strip()


def load_dotenv(path: Path | None = None) -> dict[str, str]:
    """Read a .env file; missing, unreadable, or non-UTF-8 files yield no values."""

    target = Path(DEFAULT_ENV_FILE) if path is None else Path(path)
    try:
        text = target.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError):
        return {}
    return parse_dotenv(text)
