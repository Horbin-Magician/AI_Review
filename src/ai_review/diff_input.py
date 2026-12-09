"""Parse unified diff text into reviewable per-file change metadata."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

EMPTY_INPUT_MESSAGE = (
    "没有可评审的代码改动，请提交包含修改内容的 unified diff/patch 文件后重试。"
)

_HUNK_RE = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@ ?(.*)$")
_GIT_FILE_RE = re.compile(r"^diff --git a/(.+) b/(.+)$")
_NEW_FILE_RE = re.compile(r"^\+\+\+ (?:b/)?(.+)$")


@dataclass
class AddedLine:
    """A line added by the diff, with its line number in the new file."""

    number: int
    text: str
    hunk_context: str = ""


@dataclass
class FileChanges:
    """Reviewable changes for one target file."""

    path: str
    old_path: str | None = None
    added: list[AddedLine] = field(default_factory=list)
    removed: list[str] = field(default_factory=list)
    hunk_context: str = ""

    def first_added_line(self) -> int | None:
        """Return the first added line number, used as a locator fallback."""

        return self.added[0].number if self.added else None


@dataclass
class ParsedDiff:
    """A parsed unified diff limited to files that actually changed."""

    text: str
    files: list[FileChanges]

    def is_reviewable(self) -> bool:
        """Return True when at least one added or removed line exists."""

        return any(file.added or file.removed for file in self.files)


def parse_diff(text: str) -> ParsedDiff:
    """Parse unified diff text, tracking new-file line numbers for added lines."""

    files: list[FileChanges] = []
    current: FileChanges | None = None
    new_line_no = 0
    in_hunk = False
    hunk_section = ""

    for raw in text.splitlines():
        git_match = _GIT_FILE_RE.match(raw)
        if git_match:
            current = FileChanges(path=git_match.group(2), old_path=git_match.group(1))
            files.append(current)
            in_hunk = False
            hunk_section = ""
            continue

        hunk_match = _HUNK_RE.match(raw)
        if hunk_match:
            if current is None:
                current = FileChanges(path="<unknown>")
                files.append(current)
            new_line_no = int(hunk_match.group(3))
            in_hunk = True
            hunk_section = hunk_match.group(5).strip()
            if hunk_section:
                current.hunk_context = hunk_section
            continue

        if not in_hunk:
            new_file_match = _NEW_FILE_RE.match(raw)
            if new_file_match and new_file_match.group(1) != "/dev/null":
                if current is None:
                    current = FileChanges(path=new_file_match.group(1))
                    files.append(current)
                else:
                    current.path = new_file_match.group(1)
            continue

        if raw.startswith("\\"):
            continue
        if raw == "":
            new_line_no += 1
            continue

        marker, body = raw[0], raw[1:]
        if marker == "+":
            if current is not None:
                current.added.append(
                    AddedLine(number=new_line_no, text=body, hunk_context=hunk_section)
                )
            new_line_no += 1
        elif marker == "-":
            if current is not None:
                current.removed.append(body)
        else:
            new_line_no += 1

    reviewable = [file for file in files if file.added or file.removed]
    return ParsedDiff(text=text, files=reviewable)
