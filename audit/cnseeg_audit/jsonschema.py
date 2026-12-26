"""A small JSON Schema validator, so the harness needs no dependency to check its
own artefacts.

It supports the keywords the harness's schemas actually use: type (including a
list of types), required, properties, additionalProperties (object form only),
items, enum, minimum and maximum. A schema keyword outside that subset is not
silently honoured, which is why the schemas are kept to the subset.
"""
from __future__ import annotations

import json
from pathlib import Path

TYPES = {
    "object": dict,
    "array": list,
    "string": str,
    "integer": int,
    "number": (int, float),
    "boolean": bool,
    "null": type(None),
}

SCHEMA_DIR = Path(__file__).resolve().parent.parent / "schemas"


def load(name):
    return json.loads((SCHEMA_DIR / name).read_text())


def _type_ok(value, expected):
    if expected in ("integer", "number") and isinstance(value, bool):
        return False
    return isinstance(value, TYPES[expected])


def validate(instance, schema, path="$"):
    """Return a list of problems. Empty means the instance satisfies the schema."""
    problems = []
    expected = schema.get("type")
    if expected is not None:
        options = expected if isinstance(expected, list) else [expected]
        if not any(_type_ok(instance, option) for option in options):
            return ["%s: expected %s, got %s" % (path, "/".join(options), type(instance).__name__)]

    if "enum" in schema and instance not in schema["enum"]:
        problems.append("%s: %r is not one of %r" % (path, instance, schema["enum"]))

    if isinstance(instance, (int, float)) and not isinstance(instance, bool):
        if "minimum" in schema and instance < schema["minimum"]:
            problems.append("%s: %r is below the minimum %r" % (path, instance, schema["minimum"]))
        if "maximum" in schema and instance > schema["maximum"]:
            problems.append("%s: %r is above the maximum %r" % (path, instance, schema["maximum"]))

    if isinstance(instance, dict):
        for key in schema.get("required", []):
            if key not in instance:
                problems.append("%s: missing required key %r" % (path, key))
        properties = schema.get("properties", {})
        for key, value in instance.items():
            if key in properties:
                problems.extend(validate(value, properties[key], "%s.%s" % (path, key)))
            else:
                extra = schema.get("additionalProperties")
                if isinstance(extra, dict):
                    problems.extend(validate(value, extra, "%s.%s" % (path, key)))
                elif extra is False:
                    problems.append("%s: unexpected key %r" % (path, key))

    if isinstance(instance, list) and isinstance(schema.get("items"), dict):
        for i, item in enumerate(instance):
            problems.extend(validate(item, schema["items"], "%s[%d]" % (path, i)))

    return problems


def validate_file(path, schema_name):
    return validate(json.loads(Path(path).read_text()), load(schema_name))
