"""Parse SEARCH/REPLACE edit blocks from a model reply.

A block names a file, the exact old lines to find, and the new lines to put there:

    proj/users.py
    <<<<<<< SEARCH
    name = data['username']
    =======
    name = data.get('username', '').strip()
    >>>>>>> REPLACE
"""

import re
from dataclasses import dataclass

SEARCH_MARKER = re.compile(r"^<{5,9} SEARCH\s*$")
DIVIDER = re.compile(r"^={5,9}\s*$")
REPLACE_MARKER = re.compile(r"^>{5,9} REPLACE\s*$")
FENCE = re.compile(r"^\s*```")


class SearchReplaceParseError(ValueError):
    """The model reply did not contain well-formed SEARCH/REPLACE blocks."""


@dataclass(frozen=True)
class SearchReplaceBlock:
    """One edit: replace the `search` lines in `path` with the `replace` lines."""

    path: str
    search: str  # whole lines, each ending in "\n"
    replace: str  # whole lines; an empty string means "delete the searched lines"


def _as_text(lines: list[str]) -> str:
    return "".join(f"{line}\n" for line in lines)


def _clean_path(line: str) -> str:
    """Remove markdown decoration such as `backticks`, **bold**, or a trailing colon."""
    return line.strip().strip("`*").rstrip(":").strip("`*").strip()


def parse_blocks(reply: str) -> list[SearchReplaceBlock]:
    """Return every SEARCH/REPLACE block in `reply`, or raise a clear error."""
    blocks: list[SearchReplaceBlock] = []
    state = "outside"  # then "search", then "replace", then back to "outside"
    path: str | None = None
    search_lines: list[str] = []
    replace_lines: list[str] = []
    block_start = 0

    for number, line in enumerate(reply.replace("\r\n", "\n").split("\n"), start=1):
        if state == "outside":
            if SEARCH_MARKER.match(line):
                if not path:
                    raise SearchReplaceParseError(
                        f"line {number}: SEARCH block has no file path above it"
                    )
                state = "search"
                block_start = number
                search_lines = []
            elif line.strip() and not FENCE.match(line):
                path = _clean_path(line)
        elif state == "search":
            if DIVIDER.match(line):
                state = "replace"
                replace_lines = []
            elif REPLACE_MARKER.match(line):
                raise SearchReplaceParseError(
                    f"line {number}: block starting at line {block_start} "
                    "is missing the ======= divider"
                )
            else:
                search_lines.append(line)
        else:
            if REPLACE_MARKER.match(line):
                if not "".join(search_lines).strip():
                    raise SearchReplaceParseError(f"line {block_start}: SEARCH section is empty")
                assert path is not None
                blocks.append(
                    SearchReplaceBlock(
                        path=path,
                        search=_as_text(search_lines),
                        replace=_as_text(replace_lines),
                    )
                )
                state = "outside"
                path = None
            else:
                replace_lines.append(line)

    if state != "outside":
        raise SearchReplaceParseError(f"block starting at line {block_start} was never closed")
    if not blocks:
        raise SearchReplaceParseError("no SEARCH/REPLACE blocks found in the reply")
    return blocks
