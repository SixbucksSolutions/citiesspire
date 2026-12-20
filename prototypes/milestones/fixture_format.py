"""Common v1 input encoding. This module is independent of the traffic engines."""

import json
from copy import deepcopy
from pathlib import Path
from typing import Any

from record_fields import unique_object
from sim_identity import json_bytes

SCHEMA = "citiesspire.traffic-case.v1"
CASES = ("queue", "merge", "lane_choice", "diversion")
SEED = 42
LIMIT = 256 * 1024
MAX_INTEGER = (1 << 53) - 1
FIXTURES = Path(__file__).resolve().parent / "fixtures" / "v1"


def _invalid_number(text):
    raise ValueError("Fixture numbers must be integers")


def _integer(text):
    if len(text) > 17 or text == "-0":
        raise ValueError("Noncanonical or oversized fixture integer")
    value = int(text)
    if not -MAX_INTEGER <= value <= MAX_INTEGER:
        raise ValueError("Integer outside the exact interoperability range")
    return value


def parse(data: bytes) -> dict:
    """Parse one bounded UTF-8 object. No result records or expressions are evaluated."""
    if len(data) > LIMIT:
        raise ValueError("Fixture exceeds 256 KiB")
    try:
        obj = json.loads(
            data.decode("utf-8"),
            object_pairs_hook=unique_object,
            parse_int=_integer,
            parse_float=_invalid_number,
            parse_constant=_invalid_number,
        )
        if not isinstance(obj, dict) or not obj:
            raise ValueError("A fixture must be a JSON object")
        json_bytes(obj)  # Reject unpaired surrogates, including escaped ones.
    except (UnicodeError, RecursionError) as exc:
        raise ValueError("Invalid fixture encoding or nesting") from exc
    return obj


def read(path: Path) -> dict:
    with path.open("rb") as f:
        return parse(f.read(LIMIT + 1))


def require_shape(body: dict, template: dict, editable: tuple[str | int, ...]) -> int:
    """A v1 vector has one declared integer intervention. All other inputs are fixed.

    Check exact JSON types (including booleans), field sets, array lengths and
    order. Comparing parsed JSON through Python equality alone accepts True as 1.
    """
    expected = deepcopy(template)
    actual: Any = body
    parent: Any = expected
    if not editable:
        raise ValueError("Missing intervention path")
    try:
        for key in editable[:-1]:
            actual, parent = actual[key], parent[key]
        last = editable[-1]
        value = actual[last]
        if type(value) is not int or type(parent[last]) is not int:
            raise ValueError("Intervention must be an integer")
        if abs(value) > MAX_INTEGER:
            raise ValueError("Intervention outside the exact interoperability range")
        parent[last] = value
    except (IndexError, KeyError, TypeError) as exc:
        raise ValueError("Missing or invalid intervention field") from exc
    if json_bytes(body) != json_bytes(expected):
        raise ValueError("Unexpected change to fixed v1 inputs")
    return value
