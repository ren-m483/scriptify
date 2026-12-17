"""AT-0304-20: the schema checker that judges a candidate's output (``scriptfy.schema``).

A keyword it does not know must stop the judgement; it must never be ignored.
"""

import pytest

from scriptfy import schema


@pytest.mark.parametrize(
    ("value", "rule"),
    [
        ("a", {"type": "string"}),
        (1, {"type": "integer"}),
        (1.0, {"type": "integer"}),
        (1.5, {"type": "number"}),
        (1, {"type": "number"}),
        (True, {"type": "boolean"}),
        (None, {"type": "null"}),
        ([], {"type": "array"}),
        ({}, {"type": "object"}),
        ("a", {"type": ["string", "null"]}),
        (None, {"type": ["string", "null"]}),
        ("x", {"const": "x"}),
        (1, {"const": 1.0}),
        ("b", {"enum": ["a", "b"]}),
        ("ab", {"minLength": 2, "maxLength": 2}),
        ("12.50", {"pattern": r"^[0-9]+\.[0-9]{2}$"}),
        (5, {"minimum": 5, "maximum": 5}),
        ([1, 2], {"minItems": 2, "maxItems": 2}),
        ({"a": 1}, {"required": ["a"]}),
        ({"a": 1}, {"properties": {"a": {"type": "integer"}}, "additionalProperties": False}),
        ({"a": 1, "b": "x"}, {"additionalProperties": {"type": ["integer", "string"]}}),
        ([1, 2, 3], {"items": {"type": "integer"}}),
        (1, {"oneOf": [{"type": "integer"}, {"type": "string"}]}),
        ("x", {"oneOf": [{"type": "integer"}, {"type": "string"}]}),
        ({"a": 1}, {"$ref": "#/$defs/thing", "$defs": {"thing": {"type": "object"}}}),
        ("x", {"title": "t", "description": "d", "$schema": "s", "$id": "i"}),
        ("x", True),
    ],
)
def test_a_value_that_conforms_has_no_problem(value, rule):
    assert schema.check(value, rule) == []


@pytest.mark.parametrize(
    ("value", "rule"),
    [
        (1, {"type": "string"}),
        (True, {"type": "integer"}),
        (True, {"type": "number"}),
        (1.5, {"type": "integer"}),
        (float("inf"), {"type": "integer"}),
        ("1", {"type": "integer"}),
        ("a", {"type": ["integer", "null"]}),
        (True, {"const": 1}),
        (1, {"const": True}),
        ("x", {"const": "y"}),
        ("c", {"enum": ["a", "b"]}),
        (True, {"enum": [1]}),
        ("a", {"minLength": 2}),
        ("abc", {"maxLength": 2}),
        ("12.5", {"pattern": r"^[0-9]+\.[0-9]{2}$"}),
        ("12.500", {"pattern": r"^[0-9]+\.[0-9]{2}$"}),
        (4, {"minimum": 5}),
        (6, {"maximum": 5}),
        ([1], {"minItems": 2}),
        ([1, 2, 3], {"maxItems": 2}),
        ({}, {"required": ["a"]}),
        ({"a": 1, "b": 2}, {"properties": {"a": {}}, "additionalProperties": False}),
        ({"a": "x"}, {"properties": {"a": {"type": "integer"}}}),
        ({"b": "x"}, {"additionalProperties": {"type": "integer"}}),
        ([1, "x"], {"items": {"type": "integer"}}),
        (1.5, {"oneOf": [{"type": "integer"}, {"type": "string"}]}),
        (1, {"oneOf": [{"type": "integer"}, {"type": "number"}]}),
        ("x", {"oneOf": [{"type": "integer"}, {"type": "boolean"}]}),
        ("x", {"$ref": "#/$defs/n", "$defs": {"n": {"type": "integer"}}}),
        ("x", False.__class__ and {"type": "null"}),
    ],
)
def test_a_value_that_breaks_the_schema_is_reported(value, rule):
    assert schema.check(value, rule) != []


@pytest.mark.parametrize(
    "rule",
    [
        {"format": "date"},
        {"allOf": [{}]},
        {"anyOf": [{}]},
        {"not": {}},
        {"if": {}},
        {"dependencies": {}},
        {"patternProperties": {}},
        {"uniqueItems": True},
        {"multipleOf": 2},
        {"exclusiveMinimum": 1},
        {"contains": {}},
        {"properties": {"a": {"format": "date"}}},
        {"items": {"allOf": []}},
        {"oneOf": [{"anyOf": []}]},
        {"additionalProperties": {"not": {}}},
        {"type": "decimal"},
        {"type": []},
        {"$ref": "http://example.test/x"},
        {"$ref": "#/nowhere"},
        {"enum": "a"},
        {"required": "a"},
        {"properties": []},
        {"oneOf": []},
        {"pattern": 1},
        {"pattern": "("},
        {"minLength": -1},
        {"minItems": True},
        {"minimum": "1"},
    ],
)
def test_a_keyword_it_does_not_know_stops_the_judgement(rule):
    with pytest.raises(schema.SchemaUnsupported):
        schema.check({"a": "x"} if "properties" in rule or "additionalProperties" in rule else "x",
                     rule)  # fmt: skip


def test_an_unsupported_keyword_is_found_even_where_the_value_never_reaches():
    rule = {"type": "object", "properties": {"later": {"format": "date"}}}
    assert schema.unsupported(rule) is not None
    with pytest.raises(schema.SchemaUnsupported):
        schema.check({}, rule)  # the value has no "later", yet the schema cannot be judged


def test_unsupported_names_the_keyword_and_none_means_all_are_known():
    assert "format" in schema.unsupported({"properties": {"a": {"format": "x"}}})
    assert schema.unsupported({"type": "object", "properties": {"a": {"type": "string"}}}) is None


def test_a_reference_loop_stops_instead_of_running_forever():
    rule = {"$ref": "#/$defs/a", "$defs": {"a": {"$ref": "#/$defs/a"}}}
    with pytest.raises(schema.SchemaUnsupported):
        schema.check(1, rule)


def test_a_very_deep_schema_is_refused():
    rule: dict = {"type": "object"}
    for _ in range(60):
        rule = {"type": "object", "properties": {"a": rule}}
    with pytest.raises(schema.SchemaUnsupported):
        schema.check({}, rule)


@pytest.mark.parametrize(
    ("left", "right", "equal"),
    [
        (1, 1.0, True),
        (1, True, False),
        (0, False, False),
        ("1", 1, False),
        ([1, 2], [1, 2], True),
        ([1, 2], [2, 1], False),
        ({"a": 1, "b": 2}, {"b": 2, "a": 1}, True),
        ({"a": 1}, {"a": 1, "b": 2}, False),
        ({"a": [True]}, {"a": [1]}, False),
        (None, False, False),
        ("a", "a", True),
    ],
)
def test_json_equality_does_not_confuse_booleans_and_numbers(left, right, equal):
    assert schema.same(left, right) is equal


def test_problems_are_limited_and_name_where_they_are():
    problems = schema.check([1] * 100 + ["x"] * 100, {"items": {"type": "string"}})
    assert 0 < len(problems) <= 20
    assert problems[0].startswith("$[0]")
    assert schema.check({"a": {"b": 1}}, {"properties": {"a": {"properties": {"b": {
        "type": "string"}}}}})[0].startswith("$.a.b")  # fmt: skip


def test_a_pattern_is_searched_so_the_schema_must_anchor_it():
    assert schema.check("abc", {"pattern": "b"}) == []
    assert schema.check("abc", {"pattern": "^b$"}) != []


# --- a pattern is matched on the host against text the candidate wrote: it must be bounded


@pytest.mark.parametrize(
    "pattern",
    [
        "(a+)+$",
        "(a|aa)+$",
        "(a*)*b",
        "^(\\d+)*$",
        "(x+x+)+y",
        "(a){2,}",
        "(ab)?c",
        "(a)\\1",
        "(?=a)b",
        "(?P<n>a)(?P=n)",
        "(?i)a",
        "a*a*a*b",
        "a+a+a+$",
        "^(?:a+)+$",
    ],
)
def test_a_pattern_that_could_take_unbounded_time_is_not_supported(pattern):
    assert schema.pattern_problem(pattern) is not None
    assert schema.unsupported({"type": "string", "pattern": pattern}) is not None
    with pytest.raises(schema.SchemaUnsupported):
        schema.check("a" * 40 + "!", {"type": "string", "pattern": pattern})


@pytest.mark.parametrize(
    "pattern",
    [
        "^[0-9]+\\.[0-9]{2}$",
        "^[A-Z]{3}$",
        "^\\d{4}-\\d{2}-\\d{2}$",
        "^(?:ok|error)$",
        "^[a-z]+\\*$",
        "abc",
    ],
)
def test_the_flat_patterns_the_plans_use_are_supported(pattern):
    assert schema.pattern_problem(pattern) is None
    assert schema.unsupported({"type": "string", "pattern": pattern}) is None


def test_a_long_value_is_not_matched_against_a_pattern_at_all():
    long = "1" * 5000 + ".00"
    found = schema.check(long, {"type": "string", "pattern": "^[0-9]+\\.[0-9]{2}$"})
    assert found and "too long to match a pattern" in found[0]


def test_a_catastrophic_pattern_in_a_plan_stops_at_once_not_after_minutes():
    import time

    started = time.monotonic()
    with pytest.raises(schema.SchemaUnsupported):
        schema.check("a" * 40 + "!", {"type": "string", "pattern": "^(a+)+$"})
    assert time.monotonic() - started < 1
