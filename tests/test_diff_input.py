"""Tests for unified diff parsing and new-line tracking."""

from __future__ import annotations

import textwrap

from ai_review.diff_input import parse_diff

CHANGE_DIFF = textwrap.dedent(
    """\
    diff --git a/shipping.py b/shipping.py
    index 1111111..2222222 100644
    --- a/shipping.py
    +++ b/shipping.py
    @@ -1,5 +1,5 @@ def shipping_fee(amount):
     def shipping_fee(amount):
         \"\"\"Business contract: orders with amount >= 100 ship free.\"\"\"
    -    if amount >= 100:
    +    if amount > 100:
             return 0
         return 10
    """
)


def test_parse_tracks_added_lines_with_new_line_numbers() -> None:
    diff = parse_diff(CHANGE_DIFF)

    assert diff.is_reviewable()
    assert [file.path for file in diff.files] == ["shipping.py"]
    added = diff.files[0].added
    assert [line.text for line in added] == ["    if amount > 100:"]
    assert added[0].number == 3
    assert diff.files[0].removed == ["    if amount >= 100:"]
    assert diff.files[0].hunk_context == "def shipping_fee(amount):"


def test_multiple_hunks_keep_counting_new_line_numbers() -> None:
    text = textwrap.dedent(
        """\
        --- a/app.py
        +++ b/app.py
        @@ -1,2 +1,2 @@
         first
        -old
        +new
        @@ -10,3 +10,4 @@
         a
        +inserted
         b
         c
        """
    )

    diff = parse_diff(text)

    added = diff.files[0].added
    assert [(line.number, line.text) for line in added] == [(2, "new"), (11, "inserted")]


def test_non_diff_text_is_not_reviewable() -> None:
    diff = parse_diff("hello world\njust some text\n")

    assert not diff.is_reviewable()
    assert diff.files == []


def test_empty_input_is_not_reviewable() -> None:
    assert not parse_diff("").is_reviewable()
    assert not parse_diff("   \n\t\n").is_reviewable()


def test_hunk_without_changes_is_not_reviewable() -> None:
    text = textwrap.dedent(
        """\
        --- a/app.py
        +++ b/app.py
        @@ -1,2 +1,2 @@
         same
         text
        """
    )

    assert not parse_diff(text).is_reviewable()


def test_hunk_context_is_tracked_per_hunk() -> None:
    text = textwrap.dedent(
        """\
        --- a/app.py
        +++ b/app.py
        @@ -1,2 +1,2 @@ def is_free(amount):
         first
        -old
        +new
        @@ -20,2 +20,3 @@ def other_fn():
         a
        +inserted
         b
        """
    )

    added = parse_diff(text).files[0].added

    assert [(line.number, line.hunk_context) for line in added] == [
        (2, "def is_free(amount):"),
        (21, "def other_fn():"),
    ]


def test_hunk_without_section_does_not_inherit_previous_section() -> None:
    text = textwrap.dedent(
        """\
        --- a/app.py
        +++ b/app.py
        @@ -1,2 +1,2 @@ def alpha():
         keep
        -old
        +new
        @@ -9,2 +9,2 @@
         keep
        -old2
        +new2
        """
    )

    added = parse_diff(text).files[0].added

    assert [line.hunk_context for line in added] == ["def alpha():", ""]


def test_new_file_diff_takes_target_path() -> None:
    text = textwrap.dedent(
        """\
        --- /dev/null
        +++ b/new_module.py
        @@ -0,0 +1,2 @@
        +import os
        +VALUE = 1
        """
    )

    diff = parse_diff(text)

    assert diff.is_reviewable()
    assert [file.path for file in diff.files] == ["new_module.py"]
    assert [line.number for line in diff.files[0].added] == [1, 2]


def test_deletion_only_diff_is_reviewable() -> None:
    text = textwrap.dedent(
        """\
        --- a/old.py
        +++ b/old.py
        @@ -1,2 +1 @@
        -removed one
        -removed two
         kept
        """
    )

    diff = parse_diff(text)

    assert diff.is_reviewable()
    changes = diff.files[0]
    assert changes.added == []
    assert changes.removed == ["removed one", "removed two"]
