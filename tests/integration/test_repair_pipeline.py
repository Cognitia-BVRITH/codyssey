"""Whole pipeline on the boundary fixture, with no provider and no Docker.

Scripted replies -> real parser and diff builder -> real validator (trusted local
executor) -> real orchestrator. Production validation uses the Docker executor.
"""

import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from codyssey.config import CodysseyConfig
from codyssey.contracts import RunStatus, Task
from codyssey.orchestrator import Orchestrator
from codyssey.repair.scripted import ScriptedReplyRepairer
from codyssey.sandbox.evidence import read_junit
from codyssey.sandbox.validator import Validator
from codyssey.storage import ArtifactStore, RunStore

GOOD_REPLY = """\
voting.py
<<<<<<< SEARCH
    return age > 18
=======
    return age >= 18
>>>>>>> REPLACE
"""

BAD_REPLY = GOOD_REPLY.replace("age > 18", "age > 21")


class TrustedFixtureExecutor:
    """Runs the trusted fixture's tests on this machine (copy of the validator test's)."""

    def run(self, task, repository, artifacts):
        path = artifacts / "junit.xml"
        result = subprocess.run(
            [
                sys.executable,
                "-m",
                "pytest",
                "--import-mode=prepend",
                f"--junitxml={path}",
                *task.fail_to_pass,
                *task.pass_to_pass,
            ],
            cwd=repository,
            capture_output=True,
            timeout=30,
        )
        return read_junit(path, task, result.returncode)


@pytest.fixture
def task(tmp_path: Path) -> Task:
    source = tmp_path / "source"
    shutil.copytree(Path(__file__).parents[1] / "fixtures" / "boundary", source)
    for args in (
        ["init"],
        ["add", "."],
        ["-c", "user.name=Test", "-c", "user.email=test@example.com", "commit", "-m", "fixture"],
    ):
        subprocess.run(["git", "-C", str(source), *args], check=True, capture_output=True)
    commit = subprocess.check_output(["git", "-C", str(source), "rev-parse", "HEAD"], text=True)
    return Task(
        id="boundary",
        repo_url=str(source),
        base_commit=commit.strip(),
        issue_title="Voting age",
        issue_body="18 must be eligible",
        environment_image="codyssey-fixture:local",
        test_command=["python", "-m", "pytest"],
        fail_to_pass=["test_voting.py::test_at_voting_age"],
        pass_to_pass=[
            "test_voting.py::test_below_voting_age",
            "test_voting.py::test_above_voting_age",
        ],
    )


def test_bad_reply_then_good_reply_ends_in_a_verified_fix(tmp_path: Path, task: Task) -> None:
    store = RunStore(tmp_path / "codyssey.db")
    artifacts = ArtifactStore(tmp_path / "runs")
    store.add_task(task)
    store.create_run(task.id, CodysseyConfig(), run_id="r1")
    repairer = ScriptedReplyRepairer([BAD_REPLY, GOOD_REPLY], tmp_path / "checkouts")
    orchestrator = Orchestrator(store, artifacts, Validator(TrustedFixtureExecutor()), repairer)

    run = orchestrator.run("r1")

    assert run.status == RunStatus.VERIFIED, run.status_reason
    statuses = [stored.attempt.status for stored in store.list_attempts("r1")]
    assert statuses == ["patch_invalid", "tests_passed"]
    assert "not found" in repairer.requests[1].feedback
    final = artifacts.final_patch_path("r1")
    assert final is not None
    assert ">= 18" in final.read_text(encoding="utf-8")
