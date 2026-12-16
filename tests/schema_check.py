"""A small JSON Schema checker for the keywords schemas/inventory.schema.json uses.

Supported: $ref (#/$defs/... and <file>.json#/$defs/... next to the schema), type
(string or list), const, enum, pattern, minimum,
maxLength, required, properties, additionalProperties (false), items, oneOf (exactly one
subschema matches). Any other
keyword makes the checker fail loudly, so the schema cannot silently use something
this checker ignores.
"""

import json
import re
from pathlib import Path

from tests.conftest import REPO_ROOT

SCHEMA_PATH = REPO_ROOT / "schemas" / "inventory.schema.json"
KNOWN = {
    "$schema", "$id", "title", "description", "$defs", "$ref", "type", "const", "enum",
    "pattern", "minimum", "maxLength", "minLength", "minItems", "maxItems", "required",
    "properties", "additionalProperties", "items", "oneOf",
}  # fmt: skip
TYPES = {
    "object": dict,
    "array": list,
    "string": str,
    "integer": int,
    "boolean": bool,
    "null": type(None),
}


def load_schema(path: Path = SCHEMA_PATH) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _is_type(value, name: str) -> bool:
    if name == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    return isinstance(value, TYPES[name])


def errors(value, schema: dict, root: dict | None = None, where: str = "$") -> list[str]:
    root = root if root is not None else schema
    unknown = set(schema) - KNOWN
    if unknown:
        raise ValueError(f"{where}: checker does not support {sorted(unknown)}")
    if "$ref" in schema:
        document, _, fragment = schema["$ref"].partition("#")
        if document:  # another schema file in the same folder
            root = load_schema(SCHEMA_PATH.parent / document)
        node = root
        for part in fragment.removeprefix("/").split("/"):
            node = node[part]
        return errors(value, node, root, where)
    found = []
    if "oneOf" in schema:
        matching = [sub for sub in schema["oneOf"] if not errors(value, sub, root, where)]
        if len(matching) != 1:
            return [f"{where}: {value!r} matches {len(matching)} of the oneOf schemas, not one"]
    if "type" in schema:
        names = schema["type"] if isinstance(schema["type"], list) else [schema["type"]]
        if not any(_is_type(value, n) for n in names):
            return [f"{where}: {value!r} is not {names}"]
    if "const" in schema and value != schema["const"]:
        found.append(f"{where}: {value!r} != {schema['const']!r}")
    if "enum" in schema and value not in schema["enum"]:
        found.append(f"{where}: {value!r} not in enum")
    if isinstance(value, str):
        if "pattern" in schema and not re.search(schema["pattern"], value):
            found.append(f"{where}: {value!r} does not match {schema['pattern']}")
        if "maxLength" in schema and len(value) > schema["maxLength"]:
            found.append(f"{where}: longer than {schema['maxLength']}")
        if "minLength" in schema and len(value) < schema["minLength"]:
            found.append(f"{where}: shorter than {schema['minLength']}")
    if isinstance(value, int) and "minimum" in schema and value < schema["minimum"]:
        found.append(f"{where}: below {schema['minimum']}")
    if isinstance(value, dict):
        for key in schema.get("required", []):
            if key not in value:
                found.append(f"{where}: missing {key}")
        props = schema.get("properties", {})
        for key, item in value.items():
            if key in props:
                found += errors(item, props[key], root, f"{where}.{key}")
            elif schema.get("additionalProperties") is False:
                found.append(f"{where}: unexpected {key}")
    if isinstance(value, list):
        if "minItems" in schema and len(value) < schema["minItems"]:
            found.append(f"{where}: fewer than {schema['minItems']} items")
        if "maxItems" in schema and len(value) > schema["maxItems"]:
            found.append(f"{where}: more than {schema['maxItems']} items")
    if isinstance(value, list) and "items" in schema:
        for index, item in enumerate(value):
            found += errors(item, schema["items"], root, f"{where}[{index}]")
    return found
