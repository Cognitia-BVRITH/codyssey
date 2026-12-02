import subprocess
from pathlib import Path

import pytest

from codyssey.repair.diffing import PatchBuildError, build_patch
from codyssey.repair.search_replace import SearchReplaceBlock

# Same content as the boundary fixture used by the validator tests.
VOTING = (
    '"""Intentionally buggy target for the first repair experiment."""\n'
    "\n"
    "\n"
    "def can_vote(age: int) -> bool:\n"
    "    return age > 18\n"
)


def write(path: Path, text: str) -> None:
    """Write text with Unix line endings on every operating system."""
    path.write_text(text, encoding="utf-8", newline="\n")


def block(path: str, search: str, replace: str) -> SearchReplaceBlock:
    return SearchReplaceBlock(path=path, search=search, replace=replace)


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    directory = tmp_path / "repo"
    directory.mkdir()
    subprocess.run(["git", "init", "-q", str(directory)], check=True)
    # Stop git from rewriting line endings, so results are the same on every OS.
    subprocess.run(["git", "-C", str(directory), "config", "core.autocrlf", "false"], check=True)
    return directory


def git_apply(repo: Path, diff: str) -> None:
    """Apply the diff the same way the validator does (check first, then apply)."""
    patch = repo.parent / "candidate.diff"
    patch.write_text(diff, encoding="utf-8", newline="")
    for args in (["--check"], []):
        subprocess.run(
            ["git", "-C", str(repo), "apply", *args, str(patch)],
            check=True,
            capture_output=True,
        )


def test_builds_the_expected_diff_for_the_voting_bug(repo: Path) -> None:
    write(repo / "voting.py", VOTING)

    built = build_patch(
        repo, [block("voting.py", "    return age > 18\n", "    return age >= 18\n")]
    )

    assert built.diff == (
        "--- a/voting.py\n"
        "+++ b/voting.py\n"
        "@@ -2,4 +2,4 @@\n"
        " \n"
        " \n"
        " def can_vote(age: int) -> bool:\n"
        "-    return age > 18\n"
        "+    return age >= 18\n"
    )
    assert built.touched_paths == ["voting.py"]


def test_diff_applies_with_git_and_fixes_the_file(repo: Path) -> None:
    write(repo / "voting.py", VOTING)
    built = build_patch(
        repo, [block("voting.py", "    return age > 18\n", "    return age >= 18\n")]
    )

    git_apply(repo, built.diff)

    assert (repo / "voting.py").read_text(encoding="utf-8").endswith("age >= 18\n")


def test_change_in_the_middle_of_a_file_still_applies(repo: Path) -> None:
    write(repo / "m.py", "a\nb\nc\nd\ne\nf\ng\n")

    built = build_patch(repo, [block("m.py", "d\n", "D\n")])
    git_apply(repo, built.diff)

    assert (repo / "m.py").read_text(encoding="utf-8") == "a\nb\nc\nD\ne\nf\ng\n"


def test_file_without_final_newline_gets_the_marker_and_stays_that_way(
    repo: Path,
) -> None:
    (repo / "n.py").write_bytes(b"x = 1\ny = 2")

    built = build_patch(repo, [block("n.py", "y = 2\n", "y = 3\n")])
    git_apply(repo, built.diff)

    assert "\\ No newline at end of file" in built.diff
    assert (repo / "n.py").read_bytes() == b"x = 1\ny = 3"


def test_windows_line_endings_are_preserved(repo: Path) -> None:
    (repo / "w.py").write_bytes(b"a = 1\r\nb = 2\r\n")

    built = build_patch(repo, [block("w.py", "a = 1\n", "a = 9\n")])
    git_apply(repo, built.diff)

    assert (repo / "w.py").read_bytes() == b"a = 9\r\nb = 2\r\n"


def test_several_blocks_for_one_file_apply_in_order_into_one_diff(repo: Path) -> None:
    write(repo / "s.py", "one\ntwo\nthree\n")

    built = build_patch(
        repo,
        [block("s.py", "one\n", "ONE\n"), block("s.py", "ONE\n", "uno\n")],
    )
    git_apply(repo, built.diff)

    assert built.touched_paths == ["s.py"]
    assert (repo / "s.py").read_text(encoding="utf-8") == "uno\ntwo\nthree\n"


def test_two_files_are_reported_in_the_order_they_first_appear(repo: Path) -> None:
    write(repo / "a.py", "x = 1\n")
    write(repo / "b.py", "y = 1\n")

    built = build_patch(
        repo,
        [block("b.py", "y = 1\n", "y = 2\n"), block("a.py", "x = 1\n", "x = 2\n")],
    )

    assert built.touched_paths == ["b.py", "a.py"]
    assert "--- a/a.py" in built.diff and "--- a/b.py" in built.diff


def test_dot_slash_paths_are_normalised(repo: Path) -> None:
    write(repo / "a.py", "x = 1\n")

    built = build_patch(repo, [block("./a.py", "x = 1\n", "x = 2\n")])

    assert built.touched_paths == ["a.py"]
    assert "--- a/a.py\n" in built.diff


def test_search_text_that_is_not_in_the_file_is_rejected(repo: Path) -> None:
    write(repo / "a.py", "x = 1\n")

    with pytest.raises(PatchBuildError, match="not found"):
        build_patch(repo, [block("a.py", "x = 5\n", "x = 6\n")])


def test_search_must_match_whole_lines_not_part_of_a_line(repo: Path) -> None:
    write(repo / "a.py", "xx = 1\n")

    with pytest.raises(PatchBuildError, match="not found"):
        build_patch(repo, [block("a.py", "x = 1\n", "x = 2\n")])


def test_search_text_that_matches_twice_is_rejected(repo: Path) -> None:
    write(repo / "a.py", "x = 1\ny = 2\nx = 1\n")

    with pytest.raises(PatchBuildError, match="matches 2 places"):
        build_patch(repo, [block("a.py", "x = 1\n", "x = 3\n")])


@pytest.mark.parametrize("path", ["../outside.py", "missing.py", "sub\\a.py"])
def test_missing_files_are_rejected(repo: Path, path: str) -> None:
    with pytest.raises(PatchBuildError, match="not an existing file"):
        build_patch(repo, [block("missing.py", "x = 1\n", "x = 2\n")])


@pytest.mark.parametrize("path", ["../outside.py", "sub\\a.py", "/etc/passwd"])
def test_unsafe_paths_are_rejected(repo: Path, path: str) -> None:
    (repo.parent / "outside.py").write_text("x = 1\n", encoding="utf-8")

    with pytest.raises(PatchBuildError, match="unsafe path"):
        build_patch(repo, [block(path, "x = 1\n", "x = 2\n")])


@pytest.mark.parametrize("path", ["test_voting.py", "tests/helpers.py", "pyproject.toml"])
def test_test_and_config_files_are_rejected_even_when_they_exist(repo: Path, path: str) -> None:
    (repo / path).parent.mkdir(parents=True, exist_ok=True)
    write(repo / path, "x = 1\n")

    with pytest.raises(PatchBuildError, match="cannot be edited"):
        build_patch(repo, [block(path, "x = 1\n", "x = 2\n")])


def test_edits_that_change_nothing_are_rejected(repo: Path) -> None:
    write(repo / "a.py", "x = 1\n")

    with pytest.raises(PatchBuildError, match="no change"):
        build_patch(repo, [block("a.py", "x = 1\n", "x = 1\n")])
