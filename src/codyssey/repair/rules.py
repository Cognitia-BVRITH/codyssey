"""Early checks on edit paths, mirroring the validator's patch policy.

The validator stays the authority and rejects these paths too. Checking here saves a
whole validation run and tells the model why before any time is spent.
"""

from pathlib import PurePosixPath

PROTECTED_NAMES = frozenset(
    {
        "tests",
        "test",
        "conftest.py",
        "pyproject.toml",
        "pytest.ini",
        "setup.cfg",
        "tox.ini",
    }
)


def protected_path_reason(path: str) -> str | None:
    """Return why `path` may not be edited, or None if it is allowed."""
    parts = path.split("/")
    if (
        not path
        or "\\" in path
        or ":" in path
        or path.startswith("/")
        or any(part in ("", ".", "..") for part in parts)
    ):
        return "unsafe path"
    if any(part.startswith(".") for part in parts):
        return "hidden files and folders cannot be edited"
    location = PurePosixPath(path)
    if (
        any(part.lower() in PROTECTED_NAMES for part in parts)
        or location.name.startswith("test_")
        or location.stem.endswith("_test")
    ):
        return "tests and project configuration cannot be edited; fix the source instead"
    return None
