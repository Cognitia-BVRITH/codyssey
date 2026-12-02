"""Apply SEARCH/REPLACE blocks to repository files and build a unified diff.

The diff uses the `a/` and `b/` path prefixes and three lines of context, which is
what `git apply` (used by the validator) expects.
"""

import difflib
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from codyssey.repair.rules import protected_path_reason
from codyssey.repair.search_replace import SearchReplaceBlock


class PatchBuildError(ValueError):
    """The edit blocks cannot be turned into a patch for this repository."""


@dataclass(frozen=True)
class BuiltPatch:
    """A unified diff plus the repo-relative paths it actually changes."""

    diff: str
    touched_paths: list[str]


def _line_matches(text: str, search: str) -> list[int]:
    """Return every index where `search` starts at the beginning of a line."""
    matches = []
    start = text.find(search)
    while start != -1:
        if start == 0 or text[start - 1] == "\n":
            matches.append(start)
        start = text.find(search, start + 1)
    return matches


def apply_block(text: str, block: SearchReplaceBlock) -> str:
    """Return `text` with `block` applied; its SEARCH lines must match exactly once."""
    eol = "\r\n" if "\r\n" in text else "\n"
    work = text.replace("\r\n", "\n")
    has_final_newline = work.endswith("\n") or not work
    if not has_final_newline:
        work += "\n"  # temporary, so the last line can match like any other

    matches = _line_matches(work, block.search)
    first_line = block.search.split("\n", 1)[0].strip()
    if not matches:
        raise PatchBuildError(
            f"{block.path}: SEARCH text not found (it starts with {first_line!r}); "
            "copy the lines exactly, including indentation"
        )
    if len(matches) > 1:
        raise PatchBuildError(
            f"{block.path}: SEARCH text matches {len(matches)} places "
            f"(it starts with {first_line!r}); add surrounding lines to make it unique"
        )

    start = matches[0]
    work = work[:start] + block.replace + work[start + len(block.search) :]
    if not has_final_newline:
        work = work.removesuffix("\n")
    return work.replace("\n", eol)


def _read_source(repo: Path, path: str) -> str:
    root = repo.resolve()
    target = (root / path).resolve()
    if "\\" in path or not target.is_relative_to(root) or not target.is_file():
        raise PatchBuildError(f"{path}: not an existing file inside the repository")
    try:
        # read_bytes keeps "\r\n" exactly as stored; read_text would convert it.
        return target.read_bytes().decode("utf-8")
    except UnicodeDecodeError as exc:
        raise PatchBuildError(f"{path}: file is not valid UTF-8") from exc


def _split_lines(text: str) -> list[str]:
    """Split on "\\n" only, keeping each line's ending (the last line may have none)."""
    parts = text.split("\n")
    lines = [part + "\n" for part in parts[:-1]]
    if parts[-1]:
        lines.append(parts[-1])
    return lines


def _unified_diff(path: str, old: str, new: str) -> str:
    out = []
    for line in difflib.unified_diff(
        _split_lines(old), _split_lines(new), f"a/{path}", f"b/{path}"
    ):
        if not line.endswith("\n"):
            line += "\n\\ No newline at end of file\n"
        out.append(line)
    return "".join(out)


def build_patch(repo: Path, blocks: list[SearchReplaceBlock]) -> BuiltPatch:
    """Apply `blocks` in order to files under `repo` and return the resulting diff."""
    originals: dict[str, str] = {}
    updated: dict[str, str] = {}
    for block in blocks:
        path = PurePosixPath(block.path).as_posix()
        reason = protected_path_reason(path)
        if reason:
            raise PatchBuildError(f"{path}: {reason}")
        if path not in originals:
            originals[path] = updated[path] = _read_source(repo, path)
        updated[path] = apply_block(updated[path], block)

    diffs = []
    touched = []
    for path, old in originals.items():
        if updated[path] != old:
            diffs.append(_unified_diff(path, old, updated[path]))
            touched.append(path)
    if not touched:
        raise PatchBuildError("the edits produce no change to any file")
    return BuiltPatch(diff="".join(diffs), touched_paths=touched)
