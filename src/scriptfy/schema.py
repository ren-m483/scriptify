"""A small JSON Schema checker for the schemas of a frozen plan (STEP 03-04).

The plan's input, output and result Schemas judge what a candidate printed and wrote. The
checker supports the keywords below and **raises ``SchemaUnsupported`` for any other**: a
keyword it does not know is never ignored, because ignoring it would let a candidate pass a
rule the plan wrote. The caller turns that into "cannot judge" (a failure), never a pass.

Supported: ``type`` (a name or a list; ``integer``, ``number``, ``string``, ``boolean``,
``null``, ``object``, ``array``), ``const``, ``enum``, ``pattern``, ``minimum``, ``maximum``,
``minLength``, ``maxLength``, ``minItems``, ``maxItems``, ``required``, ``properties``,
``additionalProperties`` (``false``, ``true`` or a schema), ``items`` (one schema), ``oneOf``
(exactly one matches), ``$ref`` (``#/...`` inside the same schema), and the notes ``$schema``,
``$id``, ``$defs``, ``title``, ``description``. Nothing here reads a file or the network.
"""

import math
import re

NOTES = frozenset({"$schema", "$id", "$defs", "title", "description"})
KEYWORDS = NOTES | {
    "type", "const", "enum", "pattern", "minimum", "maximum", "minLength", "maxLength",
    "minItems", "maxItems", "required", "properties", "additionalProperties", "items",
    "oneOf", "$ref",
}  # fmt: skip
TYPES = ("object", "array", "string", "integer", "number", "boolean", "null")
MAX_DEPTH = 32
MAX_REPORTED = 20


class SchemaUnsupported(ValueError):
    """The schema uses something this checker does not understand."""


def _is_number(value) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool)


def _is_type(value, name: str) -> bool:
    if name == "object":
        return isinstance(value, dict)
    if name == "array":
        return isinstance(value, list)
    if name == "string":
        return isinstance(value, str)
    if name == "boolean":
        return isinstance(value, bool)
    if name == "null":
        return value is None
    if name == "integer":
        return (isinstance(value, int) and not isinstance(value, bool)) or (
            isinstance(value, float) and math.isfinite(value) and value == int(value)
        )
    if name == "number":
        return _is_number(value)
    raise SchemaUnsupported(f"unknown type {name!r}")


def same(left, right) -> bool:
    """JSON equality: ``1`` and ``true`` differ, ``1`` and ``1.0`` are the same number."""
    if isinstance(left, bool) or isinstance(right, bool):
        return isinstance(left, bool) and isinstance(right, bool) and left == right
    if _is_number(left) and _is_number(right):
        return left == right
    if isinstance(left, dict) and isinstance(right, dict):
        return left.keys() == right.keys() and all(same(left[k], right[k]) for k in left)
    if isinstance(left, list) and isinstance(right, list):
        return len(left) == len(right) and all(same(a, b) for a, b in zip(left, right, strict=True))
    return type(left) is type(right) and left == right


def _resolve(root: dict, reference) -> dict:
    if not isinstance(reference, str) or not reference.startswith("#/"):
        raise SchemaUnsupported("$ref must be a pointer inside the schema (#/...)")
    node = root
    for part in reference[2:].split("/"):
        part = part.replace("~1", "/").replace("~0", "~")
        if not isinstance(node, dict) or part not in node:
            raise SchemaUnsupported(f"$ref {reference!r} does not lead anywhere")
        node = node[part]
    if not isinstance(node, dict):
        raise SchemaUnsupported(f"$ref {reference!r} does not lead to a schema")
    return node


def _limit(schema: dict, name: str) -> int | None:
    limit = schema.get(name)
    if limit is None:
        return None
    if isinstance(limit, bool) or not isinstance(limit, int) or limit < 0:
        raise SchemaUnsupported(f"{name} must be a whole number of 0 or more")
    return limit


def _check(value, schema, root: dict, where: str, depth: int) -> list[str]:
    if depth > MAX_DEPTH:
        raise SchemaUnsupported("the schema is nested too deeply")
    if schema is True:
        return []
    if not isinstance(schema, dict):
        raise SchemaUnsupported(f"{where}: a schema must be an object")
    unknown = set(schema) - KEYWORDS
    if unknown:
        raise SchemaUnsupported(f"{where}: unsupported keyword {sorted(unknown)[0]!r}")
    if "$ref" in schema:
        return _check(value, _resolve(root, schema["$ref"]), root, where, depth + 1)
    found: list[str] = []
    if "type" in schema:
        names = schema["type"] if isinstance(schema["type"], list) else [schema["type"]]
        if not names or not all(isinstance(n, str) and n in TYPES for n in names):
            raise SchemaUnsupported(f"{where}: type must name {', '.join(TYPES)}")
        if not any(_is_type(value, n) for n in names):
            return [f"{where}: is not of type {'/'.join(names)}"]
    if "const" in schema and not same(value, schema["const"]):
        found.append(f"{where}: is not the required constant")
    if "enum" in schema:
        options = schema["enum"]
        if not isinstance(options, list):
            raise SchemaUnsupported(f"{where}: enum must be a list")
        if not any(same(value, option) for option in options):
            found.append(f"{where}: is not one of the allowed values")
    if isinstance(value, str):
        found += _check_string(value, schema, where)
    if _is_number(value):
        found += _check_number(value, schema, where)
    if isinstance(value, list):
        found += _check_array(value, schema, root, where, depth)
    if isinstance(value, dict):
        found += _check_object(value, schema, root, where, depth)
    if "oneOf" in schema:
        options = schema["oneOf"]
        if not isinstance(options, list) or not options:
            raise SchemaUnsupported(f"{where}: oneOf must be a non-empty list")
        matching = sum(not _check(value, sub, root, where, depth + 1) for sub in options)
        if matching != 1:
            found.append(f"{where}: matches {matching} of the oneOf schemas, not exactly one")
    return found


def _check_number(value, schema: dict, where: str) -> list[str]:
    found = []
    for name, outside in (("minimum", lambda v, m: v < m), ("maximum", lambda v, m: v > m)):
        if name in schema:
            limit = schema[name]
            if not _is_number(limit):
                raise SchemaUnsupported(f"{where}: {name} must be a number")
            if outside(value, limit):
                found.append(f"{where}: is outside the {name} {limit}")
    return found


PATTERN_VALUE_MAX = 1024
_GROUP_REPEAT = re.compile(r"(?<!\\)\)\s*(?:[*+?]|\{\d*,?\d*\})")
_BACKREF = re.compile(r"\\[1-9]|\(\?[^:]|\\k<")
_UNBOUNDED = re.compile(r"(?<!\\)(?:[*+]|\{\d+,\})")


def pattern_problem(pattern: str) -> str | None:
    """Why this pattern is refused (None: it can be matched safely on this computer).

    The pattern is matched here, on the host, against text a candidate wrote, so it must not
    be able to take unbounded time: no repeated group, no back reference, no look-around or
    other ``(?`` form except ``(?:``, and at most two unbounded repeats. (Every pattern the
    plans use so far is an anchored, flat one such as ``^[0-9]+\\.[0-9]{2}$``.)
    """
    try:
        re.compile(pattern)
    except re.error:
        return "pattern is not a regular expression"
    if _GROUP_REPEAT.search(pattern):
        return "pattern repeats a group, which could take unbounded time to match"
    if _BACKREF.search(pattern):
        return "pattern uses a back reference or a (? form, which is not supported"
    if len(_UNBOUNDED.findall(pattern)) > 2:  # noqa: PLR2004
        return "pattern has more than two unbounded repeats, which could take too long to match"
    return None


def _check_string(value: str, schema: dict, where: str) -> list[str]:
    found = []
    low, high = _limit(schema, "minLength"), _limit(schema, "maxLength")
    if low is not None and len(value) < low:
        found.append(f"{where}: is shorter than {low}")
    if high is not None and len(value) > high:
        found.append(f"{where}: is longer than {high}")
    if "pattern" in schema:
        pattern = schema["pattern"]
        if not isinstance(pattern, str):
            raise SchemaUnsupported(f"{where}: pattern must be text")
        problem = pattern_problem(pattern)
        if problem is not None:
            raise SchemaUnsupported(f"{where}: {problem}")
        if len(value) > PATTERN_VALUE_MAX:
            found.append(
                f"{where}: is longer than {PATTERN_VALUE_MAX}, too long to match a pattern"
            )
            return found
        matched = re.search(pattern, value) is not None
        if not matched:
            found.append(f"{where}: does not match the pattern")
    return found


def _check_array(value: list, schema: dict, root: dict, where: str, depth: int) -> list[str]:
    found = []
    low, high = _limit(schema, "minItems"), _limit(schema, "maxItems")
    if low is not None and len(value) < low:
        found.append(f"{where}: has fewer than {low} items")
    if high is not None and len(value) > high:
        found.append(f"{where}: has more than {high} items")
    if "items" in schema:
        for position, item in enumerate(value):
            found += _check(item, schema["items"], root, f"{where}[{position}]", depth + 1)
            if len(found) > MAX_REPORTED:
                break
    return found


def _check_object(value: dict, schema: dict, root: dict, where: str, depth: int) -> list[str]:
    found = []
    required = schema.get("required", [])
    if not isinstance(required, list) or not all(isinstance(n, str) for n in required):
        raise SchemaUnsupported(f"{where}: required must be a list of names")
    found += [f"{where}: lacks {name!r}" for name in required if name not in value]
    properties = schema.get("properties", {})
    if not isinstance(properties, dict):
        raise SchemaUnsupported(f"{where}: properties must be an object")
    for name, sub in properties.items():
        if name in value:
            found += _check(value[name], sub, root, f"{where}.{name}", depth + 1)
    extra = schema.get("additionalProperties", True)
    for name in value:
        if name in properties:
            continue
        if extra is False:
            found.append(f"{where}: has the unexpected key {name!r}")
        elif extra is not True:
            found += _check(value[name], extra, root, f"{where}.{name}", depth + 1)
    return found[:MAX_REPORTED]


def check(value, schema: dict) -> list[str]:
    """The ways ``value`` breaks ``schema`` (up to 20; empty means it conforms).

    Raises ``SchemaUnsupported`` if the schema uses anything this checker does not know.
    """
    _walk(schema, schema, 0)
    return _check(value, schema, schema, "$", 0)[:MAX_REPORTED]


def unsupported(schema) -> str | None:
    """None if every keyword in ``schema`` is supported, else the first thing that is not."""
    try:
        _walk(schema, schema, 0)
    except SchemaUnsupported as exc:
        return str(exc)
    return None


def _walk(schema, root: dict, depth: int) -> None:
    """Visit every sub-schema, so an unsupported keyword is found even where no value is."""
    if depth > MAX_DEPTH:
        raise SchemaUnsupported("the schema is nested too deeply")
    if schema is True:
        return
    if not isinstance(schema, dict):
        raise SchemaUnsupported("a schema must be an object")
    unknown = set(schema) - KEYWORDS
    if unknown:
        raise SchemaUnsupported(f"unsupported keyword {sorted(unknown)[0]!r}")
    if "$ref" in schema:
        _resolve(root, schema["$ref"])
        return
    _arguments(schema)
    options = schema.get("oneOf")
    for sub in options if isinstance(options, list) else []:
        _walk(sub, root, depth + 1)
    properties = schema.get("properties")
    for sub in properties.values() if isinstance(properties, dict) else []:
        _walk(sub, root, depth + 1)
    if "items" in schema:
        _walk(schema["items"], root, depth + 1)
    if isinstance(schema.get("additionalProperties"), dict):
        _walk(schema["additionalProperties"], root, depth + 1)


def _arguments(schema: dict) -> None:
    """Every keyword's argument must be of the kind it needs, whatever value is judged."""
    if "type" in schema:
        names = schema["type"] if isinstance(schema["type"], list) else [schema["type"]]
        if not names or not all(isinstance(n, str) and n in TYPES for n in names):
            raise SchemaUnsupported(f"type must name {', '.join(TYPES)}")
    for name in ("minLength", "maxLength", "minItems", "maxItems"):
        _limit(schema, name)
    for name in ("minimum", "maximum"):
        if name in schema and not _is_number(schema[name]):
            raise SchemaUnsupported(f"{name} must be a number")
    if "enum" in schema and not isinstance(schema["enum"], list):
        raise SchemaUnsupported("enum must be a list")
    if "pattern" in schema:
        if not isinstance(schema["pattern"], str):
            raise SchemaUnsupported("pattern must be text")
        problem = pattern_problem(schema["pattern"])
        if problem is not None:
            raise SchemaUnsupported(problem)
    required = schema.get("required", [])
    if not isinstance(required, list) or not all(isinstance(n, str) for n in required):
        raise SchemaUnsupported("required must be a list of names")
    if not isinstance(schema.get("properties", {}), dict):
        raise SchemaUnsupported("properties must be an object")
    if "oneOf" in schema and (not isinstance(schema["oneOf"], list) or not schema["oneOf"]):
        raise SchemaUnsupported("oneOf must be a non-empty list")
