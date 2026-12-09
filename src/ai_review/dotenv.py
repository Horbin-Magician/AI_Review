"""Minimal .env reader so LLM credentials may live in a git-ignored file."""

from __future__ import annotations

import re
from pathlib import Path

DEFAULT_ENV_FILE = ".env"
_EXPORT_PREFIX = re.compile(r"^export[ \t]+")
_INLINE_COMMENT = re.compile(r"(?:^|\s+)#.*$")


def parse_dotenv(text: str) -> dict[str, str]:
    """Parse KEY=VALUE lines, skipping blanks, comments, and malformed entries."""

    values: dict[str, str] = {}
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        line = _EXPORT_PREFIX.sub("", line)
        key, separator, value = line.partition("=")
        key = key.strip()
        if not separator or not key or any(char.isspace() for char in key):
            continue
        values[key] = _parse_value(value.strip())
    return values


def _parse_value(value: str) -> str:
    if value[:1] in ("'", '"'):
        closing = value.find(value[0], 1)
        trailing = value[closing + 1 :].strip() if closing != -1 else ""
        if closing != -1 and (not trailing or trailing.startswith("#")):
            return value[1:closing]
    return _INLINE_COMMENT.sub("", value).strip()


def load_dotenv(path: Path | None = None) -> dict[str, str]:
    """Read a .env file; missing, unreadable, or non-UTF-8 files yield no values."""

    target = Path(DEFAULT_ENV_FILE) if path is None else Path(path)
    try:
        text = target.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError):
        return {}
    return parse_dotenv(text)
