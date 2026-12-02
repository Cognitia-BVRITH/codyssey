import subprocess
from pathlib import Path

import pytest

from codyssey.contracts import PatchCandidate
from codyssey.repair.rules import protected_path_reason
from codyssey.sandbox.validator import apply_candidate

ALLOWED = ["voting.py", "pkg/mod.py", "src/app/utils.py", "contest.py", "latest.py"]
PROTECTED = [
    "tests/helpers.py",
    "test_voting.py",
    "voting_test.py",
    "conftest.py",
    "pkg/conftest.py",
    "pyproject.toml",
    "setup.cfg",
    "pytest.ini",
    "tox.ini",
    ".github/workflows/ci.yml",
    ".hidden.py",
    "Tests/a.py",
    "pkg/Test/a.py",
]


@pytest.mark.parametrize("path", ALLOWED)
def test_source_files_are_allowed(path: str) -> None:
    assert protected_path_reason(path) is None


@pytest.mark.parametrize("path", PROTECTED)
def test_tests_config_and_hidden_paths_are_protected(path: str) -> None:
    assert protected_path_reason(path) is not None


@pytest.mark.parametrize("path", ["", ".", "../a.py", "/a.py", "a//b.py", "a\\b.py", "a:b.py"])
def test_unsafe_paths_are_reported_as_unsafe(path: str) -> None:
    assert protected_path_reason(path) == "unsafe path"


@pytest.mark.parametrize("path", ALLOWED + PROTECTED)
def test_rules_agree_with_the_validators_policy(tmp_path: Path, path: str) -> None:
    """Fails if the validator's path policy changes and this copy is left behind."""
    repo = tmp_path / "repo"
    target = repo / path
    target.parent.mkdir(parents=True)
    target.write_text("x = 1\n", encoding="utf-8", newline="\n")
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    diff = f"--- a/{path}\n+++ b/{path}\n@@ -1 +1 @@\n-x = 1\n+x = 2\n"
    candidate = PatchCandidate(diff=diff, method="deterministic", touched_paths=[path])

    validator_rejects = False
    try:
        apply_candidate(repo, candidate)
    except ValueError as exc:
        assert "protected or unsafe path" in str(exc)
        validator_rejects = True

    assert (protected_path_reason(path) is not None) == validator_rejects
