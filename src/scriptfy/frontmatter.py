"""Parse and check the frontmatter of a SKILL.md (STEP 01-02).

The YAML text is tokenised by PyYAML's pure-Python parser (``yaml.BaseLoader``),
but Scriptfy builds the values from the parser's events itself. PyYAML's
constructors are never used, so no value is converted to another type, merge
keys are never expanded and no object is ever created from a tag. Aliases,
anchors and explicit tags are refused, duplicate keys are refused at any depth,
and parsing stops as soon as the nesting goes deeper than ``MAX_DEPTH``.

The rules for name and description follow the Agent Skills specification
(ADR 0001 §2.4, ADR 0002 §6). See docs/specs/inventory.md §3.
"""

import re
from dataclasses import dataclass

import yaml

MAX_DEPTH = 10  # the top-level mapping counts as 1
NAME_MAX = 64
DESCRIPTION_MAX = 1024
NAME_PATTERN = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
DELIMITER = "---"

# Problem codes in reporting order: ``status`` is the first one found.
ORDER = [
    "missing_frontmatter",
    "invalid_encoding",
    "invalid_yaml",
    "duplicate_key",
    "nesting_too_deep",
    "not_a_mapping",
    "missing_name",
    "invalid_name",
    "name_too_long",
    "name_mismatch",
    "missing_description",
    "invalid_description",
    "description_too_long",
]


@dataclass(frozen=True)
class Frontmatter:
    status: str  # "valid" or the first problem
    problems: list[str]
    data: dict | None  # the parsed mapping, when there is one
    name: str | None  # reported only when it is a string within NAME_MAX
    description: str | None  # reported only when it is a non-empty string within DESCRIPTION_MAX
    body: str | None  # the text after the frontmatter (all of it when there is none)


class _Problem(Exception):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def _lines(text: str) -> list[str]:
    """Split on LF only, keeping the line ends (str.splitlines splits on more)."""
    return re.findall(r"[^\n]*\n|[^\n]+\Z", text)


def _split(text: str) -> tuple[str, str] | None:
    """Return (yaml text, body), or None when the file has no frontmatter."""
    lines = _lines(text)
    if not lines or lines[0].rstrip("\r\n") != DELIMITER:
        return None
    for index in range(1, len(lines)):
        if lines[index].rstrip("\r\n") == DELIMITER:
            return "".join(lines[1:index]), "".join(lines[index + 1 :])
    raise _Problem("invalid_yaml")  # opened but never closed


class _Builder:
    """Build plain dicts, lists and strings from PyYAML events."""

    _MISSING = object()

    def __init__(self) -> None:
        self.stack: list[list] = []  # [container, pending key or _MISSING, keys seen]
        self.root = self._MISSING
        self.documents = 0

    def feed(self, event: yaml.Event) -> None:
        if isinstance(event, yaml.StreamStartEvent | yaml.StreamEndEvent | yaml.DocumentEndEvent):
            return
        if isinstance(event, yaml.DocumentStartEvent):
            self.documents += 1
            if self.documents > 1:
                raise _Problem("invalid_yaml")
            return
        if isinstance(event, yaml.AliasEvent):
            raise _Problem("invalid_yaml")
        if getattr(event, "anchor", None) is not None or getattr(event, "tag", None) is not None:
            raise _Problem("invalid_yaml")
        if isinstance(event, yaml.ScalarEvent):
            self._add(event.value, scalar=True)
        elif isinstance(event, yaml.MappingStartEvent | yaml.SequenceStartEvent):
            if len(self.stack) + 1 > MAX_DEPTH:
                raise _Problem("nesting_too_deep")
            container = {} if isinstance(event, yaml.MappingStartEvent) else []
            self.stack.append([container, self._MISSING, set()])
        elif isinstance(event, yaml.MappingEndEvent | yaml.SequenceEndEvent):
            container, _, _ = self.stack.pop()
            self._add(container, scalar=False)
        else:  # pragma: no cover - PyYAML has no other event types
            raise _Problem("invalid_yaml")

    def _add(self, value, scalar: bool) -> None:
        if not self.stack:
            self.root = value
            return
        frame = self.stack[-1]
        container = frame[0]
        if isinstance(container, list):
            container.append(value)
        elif frame[1] is self._MISSING:  # this value is a key
            if not scalar:
                raise _Problem("invalid_yaml")  # complex keys are not allowed
            if value in frame[2]:
                raise _Problem("duplicate_key")
            frame[2].add(value)
            frame[1] = value
        else:
            container[frame[1]] = value
            frame[1] = self._MISSING

    def result(self):
        return {} if self.root is self._MISSING else self.root  # empty frontmatter


def _load(yaml_text: str):
    builder = _Builder()
    try:
        for event in yaml.parse(yaml_text, Loader=yaml.BaseLoader):
            builder.feed(event)
    except yaml.YAMLError as exc:
        raise _Problem("invalid_yaml") from exc
    except RecursionError as exc:
        raise _Problem("invalid_yaml") from exc
    return builder.result()


def _field_problems(data: dict, dir_name: str) -> list[str]:
    problems = []
    name = data.get("name")
    if name is None or name == "":
        problems.append("missing_name")
    elif not isinstance(name, str):
        problems.append("invalid_name")
    else:
        if not NAME_PATTERN.fullmatch(name):
            problems.append("invalid_name")
        if len(name) > NAME_MAX:
            problems.append("name_too_long")
        if name != dir_name:
            problems.append("name_mismatch")
    description = data.get("description")
    if description is None or description == "":
        problems.append("missing_description")
    elif not isinstance(description, str):
        problems.append("invalid_description")
    elif len(description) > DESCRIPTION_MAX:
        problems.append("description_too_long")
    return problems


def _result(problems: list[str], data=None, body=None) -> Frontmatter:
    problems = sorted(set(problems), key=ORDER.index)
    name = description = None
    if isinstance(data, dict):
        value = data.get("name")
        if isinstance(value, str) and 0 < len(value) <= NAME_MAX:
            name = value
        value = data.get("description")
        if isinstance(value, str) and 0 < len(value) <= DESCRIPTION_MAX:
            description = value
    return Frontmatter(
        status=problems[0] if problems else "valid",
        problems=problems,
        data=data if isinstance(data, dict) else None,
        name=name,
        description=description,
        body=body,
    )


def parse(raw: bytes, dir_name: str) -> Frontmatter:
    """Check the frontmatter of SKILL.md content ``raw`` for a skill folder named ``dir_name``."""
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        return _result(["invalid_encoding"])
    try:
        split = _split(text)
    except _Problem as problem:
        return _result([problem.code])
    if split is None:
        return _result(["missing_frontmatter"], body=text)
    yaml_text, body = split
    try:
        data = _load(yaml_text)
    except _Problem as problem:
        return _result([problem.code], body=body)
    if not isinstance(data, dict):
        return _result(["not_a_mapping"], body=body)
    return _result(_field_problems(data, dir_name), data=data, body=body)
