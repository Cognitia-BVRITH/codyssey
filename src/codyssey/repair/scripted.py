"""A repairer whose "model" is a list of canned replies, for tests and demos.

Every reply goes through the real parser and diff builder, so everything except the
provider call is exercised. The real LLM repairer replaces the canned replies with
provider output but reuses the same pipeline.
"""

import hashlib
import shutil
from collections.abc import Iterable
from pathlib import Path

from codyssey.contracts import RepairOutcome, RepairUsage, Task
from codyssey.orchestrator import RepairRequest
from codyssey.repair.reply import outcome_from_reply
from codyssey.repository import checkout


def checkout_for(task: Task, cache_dir: Path) -> Path:
    """Return a checkout of the task's repo at its base commit, cloning only once.

    The checkout is for reading only: repair components never modify it, and only
    the validator applies patches (in its own fresh checkout).
    """
    key = hashlib.sha256(task.repo_url.encode("utf-8")).hexdigest()[:12]
    destination = cache_dir / f"{key}@{task.base_commit}"
    if destination.exists():
        return destination
    # Clone next to the final name and rename when done, so a crash halfway never
    # leaves a broken folder that later calls would mistake for a good checkout.
    partial = destination.with_name(destination.name + ".partial")
    if partial.exists():
        shutil.rmtree(partial)
    cache_dir.mkdir(parents=True, exist_ok=True)
    checkout(task.repo_url, task.base_commit, partial)
    partial.rename(destination)
    return destination


class ScriptedReplyRepairer:
    """Implements the orchestrator's `Repairer` by replaying canned model replies."""

    def __init__(
        self,
        replies: Iterable[str],
        cache_dir: Path,
        usage: RepairUsage | None = None,
    ) -> None:
        self._replies = iter(replies)
        self._cache_dir = cache_dir
        self._usage = usage
        self.requests: list[RepairRequest] = []

    def propose(self, request: RepairRequest) -> RepairOutcome:
        self.requests.append(request)
        try:
            reply = next(self._replies)
        except StopIteration:
            raise AssertionError("ScriptedReplyRepairer has no reply left") from None
        repo = checkout_for(request.task, self._cache_dir)
        return outcome_from_reply(repo, reply, self._usage)
