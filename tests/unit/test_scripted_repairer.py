import subprocess
from pathlib import Path
from typing import cast

import pytest

from codyssey.budget import Remaining
from codyssey.contracts import RepairUsage, Task
from codyssey.orchestrator import RepairRequest
from codyssey.repair.scripted import ScriptedReplyRepairer, checkout_for

VOTING = "def can_vote(age: int) -> bool:\n    return age > 18\n"

GOOD_REPLY = """\
voting.py
<<<<<<< SEARCH
    return age > 18
=======
    return age >= 18
>>>>>>> REPLACE
"""

BAD_REPLY = GOOD_REPLY.replace("age > 18", "age > 21")

# These tests do not read the budget, so a placeholder is enough.
NO_BUDGET = cast(Remaining, None)


def git(*args: str, cwd: Path) -> str:
    result = subprocess.run(
        ["git", "-c", "user.name=Test", "-c", "user.email=test@example.com", *args],
        cwd=cwd,
        check=True,
        capture_output=True,
        text=True,
    )
    return result.stdout.strip()


@pytest.fixture
def task(tmp_path: Path) -> Task:
    source = tmp_path / "source"
    source.mkdir()
    (source / "voting.py").write_text(VOTING, encoding="utf-8", newline="\n")
    git("init", "-q", cwd=source)
    git("add", ".", cwd=source)
    git("commit", "-q", "-m", "fixture", cwd=source)
    return Task(
        id="boundary",
        repo_url=str(source),
        base_commit=git("rev-parse", "HEAD", cwd=source),
        issue_title="Voting age",
        issue_body="18 must be eligible",
        environment_image="codyssey-fixture:local",
        test_command=["python", "-m", "pytest"],
        fail_to_pass=["test_voting.py::test_at_voting_age"],
        pass_to_pass=["test_voting.py::test_below_voting_age"],
    )


def request(task: Task, number: int = 1) -> RepairRequest:
    return RepairRequest(task, number, None, NO_BUDGET)


def test_checkout_is_cloned_once_and_reused(task: Task, tmp_path: Path) -> None:
    cache = tmp_path / "cache"

    first = checkout_for(task, cache)
    (first / "marker.txt").write_text("still here", encoding="utf-8")
    second = checkout_for(task, cache)

    assert second == first
    assert (first / "voting.py").is_file()
    assert (second / "marker.txt").exists()  # not re-cloned


def test_leftover_partial_clone_is_cleaned_up(task: Task, tmp_path: Path) -> None:
    cache = tmp_path / "cache"
    first = checkout_for(task, cache)
    leftover = first.with_name(first.name + ".partial")
    leftover.mkdir()
    (leftover / "junk.txt").write_text("from a crashed run", encoding="utf-8")
    first.rename(tmp_path / "moved")  # force a fresh checkout

    fresh = checkout_for(task, cache)

    assert (fresh / "voting.py").is_file()
    assert not leftover.exists()


def test_replays_replies_in_order_through_the_real_pipeline(task: Task, tmp_path: Path) -> None:
    usage = RepairUsage(input_tokens=500, output_tokens=50, latency_ms=300)
    repairer = ScriptedReplyRepairer([BAD_REPLY, GOOD_REPLY], tmp_path / "cache", usage)

    first = repairer.propose(request(task, 1))
    second = repairer.propose(request(task, 2))

    assert first.candidate is None
    assert first.rejection_reason is not None
    assert "not found" in first.rejection_reason
    assert second.candidate is not None
    assert second.candidate.touched_paths == ["voting.py"]
    diff = second.candidate.diff.replace("\r\n", "\n")
    assert "+    return age >= 18\n" in diff
    assert first.usage == second.usage == usage
    assert [r.attempt_number for r in repairer.requests] == [1, 2]


def test_reading_the_checkout_never_modifies_it(task: Task, tmp_path: Path) -> None:
    repairer = ScriptedReplyRepairer([GOOD_REPLY], tmp_path / "cache")

    repairer.propose(request(task))

    repo = checkout_for(task, tmp_path / "cache")
    assert git("status", "--porcelain", cwd=repo) == ""


def test_running_out_of_replies_fails_loudly(task: Task, tmp_path: Path) -> None:
    repairer = ScriptedReplyRepairer([], tmp_path / "cache")

    with pytest.raises(AssertionError, match="no reply left"):
        repairer.propose(request(task))
