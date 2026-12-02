from pathlib import Path

from codyssey.contracts import RepairUsage
from codyssey.repair.reply import outcome_from_reply

GOOD_REPLY = """\
voting.py
<<<<<<< SEARCH
    return age > 18
=======
    return age >= 18
>>>>>>> REPLACE
"""


def make_repo(tmp_path: Path) -> Path:
    (tmp_path / "voting.py").write_text(
        "def can_vote(age: int) -> bool:\n    return age > 18\n",
        encoding="utf-8",
        newline="\n",
    )
    return tmp_path


def test_good_reply_becomes_a_candidate_and_keeps_usage(tmp_path: Path) -> None:
    usage = RepairUsage(input_tokens=1200, output_tokens=80, latency_ms=900)

    outcome = outcome_from_reply(make_repo(tmp_path), GOOD_REPLY, usage)

    assert outcome.rejection_reason is None
    assert outcome.candidate is not None
    assert outcome.candidate.method == "llm"
    assert outcome.candidate.touched_paths == ["voting.py"]
    assert "+    return age >= 18\n" in outcome.candidate.diff
    assert outcome.usage == usage


def test_reply_without_blocks_is_rejected_but_still_charged(tmp_path: Path) -> None:
    usage = RepairUsage(input_tokens=900, output_tokens=40, latency_ms=500)

    outcome = outcome_from_reply(make_repo(tmp_path), "Sorry, I cannot help.", usage)

    assert outcome.candidate is None
    assert outcome.rejection_reason is not None
    assert "no SEARCH/REPLACE blocks" in outcome.rejection_reason
    assert outcome.usage == usage


def test_search_text_that_is_not_in_the_file_is_rejected(tmp_path: Path) -> None:
    reply = GOOD_REPLY.replace("age > 18", "age > 21")

    outcome = outcome_from_reply(make_repo(tmp_path), reply)

    assert outcome.candidate is None
    assert outcome.rejection_reason is not None
    assert "not found" in outcome.rejection_reason


def test_usage_defaults_to_zero_and_method_can_be_overridden(tmp_path: Path) -> None:
    outcome = outcome_from_reply(make_repo(tmp_path), GOOD_REPLY, method="deterministic")

    assert outcome.usage == RepairUsage()
    assert outcome.candidate is not None
    assert outcome.candidate.method == "deterministic"
