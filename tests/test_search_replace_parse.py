import pytest

from codyssey.repair.search_replace import (
    SearchReplaceBlock,
    SearchReplaceParseError,
    parse_blocks,
)

ONE_BLOCK = """\
proj/users.py
<<<<<<< SEARCH
    name = data['username']
=======
    name = data.get('username', '').strip()
>>>>>>> REPLACE
"""


def test_parses_a_single_block() -> None:
    assert parse_blocks(ONE_BLOCK) == [
        SearchReplaceBlock(
            path="proj/users.py",
            search="    name = data['username']\n",
            replace="    name = data.get('username', '').strip()\n",
        )
    ]


def test_parses_several_blocks_for_different_files() -> None:
    reply = ONE_BLOCK + (
        "proj/voting.py\n"
        "<<<<<<< SEARCH\n"
        "    return age > 18\n"
        "=======\n"
        "    return age >= 18\n"
        ">>>>>>> REPLACE\n"
    )

    blocks = parse_blocks(reply)

    assert [b.path for b in blocks] == ["proj/users.py", "proj/voting.py"]
    assert blocks[1].replace == "    return age >= 18\n"


def test_ignores_chatter_fences_and_markdown_around_the_path() -> None:
    reply = (
        "Here is the fix:\n"
        "\n"
        "```python\n"
        "**`proj/users.py`:**\n"
        "<<<<<<< SEARCH\n"
        "x = 1\n"
        "=======\n"
        "x = 2\n"
        ">>>>>>> REPLACE\n"
        "```\n"
        "Hope that helps!\n"
    )

    (block,) = parse_blocks(reply)

    assert block.path == "proj/users.py"
    assert (block.search, block.replace) == ("x = 1\n", "x = 2\n")


def test_handles_windows_line_endings() -> None:
    (block,) = parse_blocks(ONE_BLOCK.replace("\n", "\r\n"))

    assert block.search == "    name = data['username']\n"


def test_empty_replace_means_delete_the_lines() -> None:
    reply = "a.py\n<<<<<<< SEARCH\nold = 1\n=======\n>>>>>>> REPLACE\n"

    (block,) = parse_blocks(reply)

    assert block.replace == ""


def test_multi_line_blocks_keep_every_line_and_indentation() -> None:
    reply = (
        "a.py\n"
        "<<<<<<< SEARCH\n"
        "if x:\n"
        "    y = 1\n"
        "=======\n"
        "if x:\n"
        "    y = 2\n"
        "    z = 3\n"
        ">>>>>>> REPLACE\n"
    )

    (block,) = parse_blocks(reply)

    assert block.search == "if x:\n    y = 1\n"
    assert block.replace == "if x:\n    y = 2\n    z = 3\n"

def test_blank_line_inside_search_is_kept() -> None:
    reply = (
        "a.py\n"
        "<<<<<<< SEARCH\n"
        "a = 1\n"
        "\n"
        "b = 2\n"
        "=======\n"
        "c = 3\n"
        ">>>>>>> REPLACE\n"
    )

    (block,) = parse_blocks(reply)

    assert block.search == "a = 1\n\nb = 2\n"
    assert block.replace == "c = 3\n"

@pytest.mark.parametrize(
    ("reply", "message"),
    [
        ("I could not find a fix.", "no SEARCH/REPLACE blocks"),
        ("<<<<<<< SEARCH\nx\n=======\ny\n>>>>>>> REPLACE\n", "no file path"),
        ("a.py\n<<<<<<< SEARCH\nx\n=======\ny\n", "never closed"),
        ("a.py\n<<<<<<< SEARCH\nx\n>>>>>>> REPLACE\n", "missing the ======="),
        ("a.py\n<<<<<<< SEARCH\n\n=======\ny\n>>>>>>> REPLACE\n", "SEARCH section"),
    ],
)
def test_malformed_replies_raise_a_descriptive_error(reply: str, message: str) -> None:
    with pytest.raises(SearchReplaceParseError, match=message):
        parse_blocks(reply)
