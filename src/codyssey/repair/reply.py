"""Turn a model reply into a RepairOutcome the orchestrator can use."""

from pathlib import Path
from typing import Literal

from codyssey.contracts import PatchCandidate, RepairOutcome, RepairUsage
from codyssey.repair.diffing import PatchBuildError, build_patch
from codyssey.repair.search_replace import SearchReplaceParseError, parse_blocks


def outcome_from_reply(
    repo: Path,
    reply: str,
    usage: RepairUsage | None = None,
    method: Literal["deterministic", "llm"] = "llm",
) -> RepairOutcome:
    """Parse `reply`, build a patch against `repo`, and wrap the result.

    A bad reply is a normal outcome, not a crash: any parse or build problem becomes
    a `rejection_reason`, and `usage` is kept so the budget still counts the tokens.
    """
    if usage is None:
        usage = RepairUsage()
    try:
        patch = build_patch(repo, parse_blocks(reply))
    except (SearchReplaceParseError, PatchBuildError) as exc:
        return RepairOutcome(rejection_reason=str(exc), usage=usage)
    candidate = PatchCandidate(diff=patch.diff, method=method, touched_paths=patch.touched_paths)
    return RepairOutcome(candidate=candidate, usage=usage)
