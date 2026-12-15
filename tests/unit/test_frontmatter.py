"""STEP 01-02 unit tests for frontmatter parsing (AT-0102-03; docs/specs/inventory.md §3)."""

import pytest

from scriptfy import frontmatter


def fm(text: str, dir_name: str = "demo") -> frontmatter.Frontmatter:
    return frontmatter.parse(text.encode("utf-8"), dir_name)


def test_valid_frontmatter_gives_name_description_and_body():
    result = fm("---\nname: demo\ndescription: Does a thing.\n---\n# Body\ntext\n")
    assert (result.status, result.problems) == ("valid", [])
    assert (result.name, result.description) == ("demo", "Does a thing.")
    assert result.data == {"name": "demo", "description": "Does a thing."}
    assert result.body == "# Body\ntext\n"


def test_crlf_line_endings_are_accepted():
    result = fm("---\r\nname: demo\r\ndescription: D.\r\n---\r\nbody\r\n")
    assert result.status == "valid"
    assert result.description == "D."


@pytest.mark.parametrize(
    "text",
    ["# no frontmatter\n", "", "name: demo\n---\n", "\n---\nname: demo\ndescription: D.\n---\n"],
)
def test_missing_frontmatter(text):
    result = fm(text)
    assert result.status == "missing_frontmatter"
    assert result.data is None
    assert result.name is None


def test_unterminated_frontmatter_is_invalid_yaml():
    assert fm("---\nname: demo\ndescription: D.\n").status == "invalid_yaml"


def test_non_utf8_is_invalid_encoding():
    result = frontmatter.parse(b"---\nname: demo\ndescription: \xff\xfe\n---\n", "demo")
    assert result.status == "invalid_encoding"


def test_broken_syntax_is_invalid_yaml():
    assert fm('---\nname: demo\ndescription: "never closed\n---\n').status == "invalid_yaml"


@pytest.mark.parametrize(
    "yaml_text",
    [
        "name: &n demo\ndescription: *n\n",  # anchor and alias
        "name: demo\ndescription: *undefined\n",  # alias without any anchor
        "base: &b {k: v}\nother:\n  <<: *b\nname: demo\ndescription: D.\n",  # merge key via alias
        "name: !!python/object:os.system demo\ndescription: D.\n",  # explicit tag
        "name: !custom demo\ndescription: D.\n",
        "? [a, b]\n: complex key\nname: demo\ndescription: D.\n",  # non-scalar key
    ],
)
def test_aliases_tags_and_complex_keys_are_invalid_yaml(yaml_text):
    result = fm(f"---\n{yaml_text}---\n")
    assert result.status == "invalid_yaml"
    assert result.name is None


@pytest.mark.parametrize(
    "yaml_text",
    [
        "name: demo\ndescription: D.\nname: other\n",
        'name: demo\ndescription: D.\n"name": other\n',
        "name: demo\ndescription: D.\nmetadata:\n  a: one\n  a: two\n",
    ],
)
def test_duplicate_keys_anywhere_are_rejected(yaml_text):
    assert fm(f"---\n{yaml_text}---\n").status == "duplicate_key"


def test_values_are_never_converted_to_other_types():
    result = fm(
        "---\nname: yes\ndescription: 0x1F\nmetadata:\n  when: 2026-12-15\n  n: 1:30\n---\n", "yes"
    )
    assert result.status == "valid"
    assert result.name == "yes"
    assert result.description == "0x1F"
    assert result.data["metadata"] == {"when": "2026-12-15", "n": "1:30"}


def _nested(depth: int) -> str:
    """Frontmatter whose deepest collection is at ``depth`` (top-level mapping = 1)."""
    lines = ["name: demo", "description: D.", "m:"]
    for level in range(2, depth):
        lines.append("  " * (level - 1) + f"l{level}:")
    lines.append("  " * (depth - 1) + "leaf: v")
    return "---\n" + "\n".join(lines) + "\n---\n"


def test_nesting_depth_ten_is_allowed_and_eleven_is_not():
    assert fm(_nested(10)).status == "valid"
    assert fm(_nested(11)).status == "nesting_too_deep"


def test_flow_sequences_count_towards_depth():
    deep = "[" * 11 + "]" * 11
    assert fm(f"---\nname: demo\ndescription: D.\nx: {deep}\n---\n").status == "nesting_too_deep"


@pytest.mark.parametrize("yaml_text", ["- a\n- b\n", "just a string\n"])
def test_top_level_must_be_a_mapping(yaml_text):
    result = fm(f"---\n{yaml_text}---\n")
    assert result.status == "not_a_mapping"
    assert result.name is None


def test_empty_frontmatter_is_an_empty_mapping():
    result = fm("---\n---\nbody\n")
    assert result.status == "missing_name"
    assert result.problems == ["missing_name", "missing_description"]


@pytest.mark.parametrize(
    ("yaml_text", "dir_name", "status"),
    [
        ("description: D.\n", "demo", "missing_name"),
        ("name: [demo]\ndescription: D.\n", "demo", "invalid_name"),
        ("name: Demo_Name\ndescription: D.\n", "Demo_Name", "invalid_name"),
        ("name: -demo\ndescription: D.\n", "-demo", "invalid_name"),
        ("name: demo-\ndescription: D.\n", "demo-", "invalid_name"),
        ("name: de--mo\ndescription: D.\n", "de--mo", "invalid_name"),
        ("name: ''\ndescription: D.\n", "demo", "missing_name"),
        (f"name: {'a' * 65}\ndescription: D.\n", "a" * 65, "name_too_long"),
        ("name: other\ndescription: D.\n", "demo", "name_mismatch"),
        ("name: demo\n", "demo", "missing_description"),
        ("name: demo\ndescription: ''\n", "demo", "missing_description"),
        ("name: demo\ndescription:\n  a: b\n", "demo", "invalid_description"),
        (f"name: demo\ndescription: {'d' * 1025}\n", "demo", "description_too_long"),
    ],
)
def test_name_and_description_rules(yaml_text, dir_name, status):
    result = fm(f"---\n{yaml_text}---\n", dir_name)
    assert result.status == status
    assert result.problems[0] == status


def test_limits_are_inclusive():
    result = fm(f"---\nname: {'a' * 64}\ndescription: {'d' * 1024}\n---\n", "a" * 64)
    assert result.status == "valid"
    assert len(result.name) == 64
    assert len(result.description) == 1024


def test_values_over_the_limit_are_not_reported():
    result = fm(f"---\nname: {'a' * 65}\ndescription: {'d' * 1025}\n---\n", "a" * 65)
    assert (result.name, result.description) == (None, None)


def test_all_problems_are_listed_in_order():
    result = fm("---\nname: other\n---\n", "demo")
    assert result.status == "name_mismatch"
    assert result.problems == ["name_mismatch", "missing_description"]
    assert result.name == "other"
