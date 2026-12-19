"""Load data-only milestone scripts. Only the listed expressions can run."""

import ast
import operator
import re
import tomllib
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from roads import MODES, Connectivity

COUNTERS: dict[Literal["population", "peak_population", "exports"], str] = {
    "population": "Current number of residents",
    "peak_population": "Highest population reached, including between checks",
    "exports": "Number of completed commercial exports",
}


@dataclass(frozen=True)
class Query:
    topic: str
    arguments: tuple[str, ...]
    check: Callable[..., bool]
    description: str


QUERIES = {
    "completed": Query(
        "projects",
        ("project",),
        operator.contains,
        "The named project has been completed",
    ),
    "connected": Query(
        "roads",
        ("source", "target", "mode"),
        Connectivity.connected,
        "A legal route in each direction between two named gateways",
    ),
    "any_connected": Query(
        "roads",
        ("mode",),
        Connectivity.any_connected,
        "At least one connected pair of gateways",
    ),
    "all_connected": Query(
        "roads",
        ("mode",),
        Connectivity.all_connected,
        "Every pair of gateways is connected, with at least two gateways",
    ),
}

COMPARISONS = {
    ast.GtE: operator.ge,
    ast.Gt: operator.gt,
    ast.Eq: operator.eq,
    ast.LtE: operator.le,
    ast.Lt: operator.lt,
    ast.NotEq: operator.ne,
}


def catalog() -> Iterable[str]:
    for name, description in COUNTERS.items():
        yield f"{name}  {description}"
    for name, query in QUERIES.items():
        yield f"{name}({', '.join(query.arguments)})  {query.description}"
    yield f"Modes: {', '.join(MODES)}. Freeway allows ramps and excludes surface streets."
    yield "Compare a counter to a nonnegative integer with >=, >, ==, <=, < or !=."
    yield "Combine conditions with and, or, not and parentheses."


Predicate = Callable[[Mapping[str, object]], bool]


def _condition(node: ast.expr, topics: set[str]) -> Predicate:
    if isinstance(node, ast.BoolOp):
        parts = [_condition(item, topics) for item in node.values]
        combine = all if isinstance(node.op, ast.And) else any
        return lambda facts: combine(part(facts) for part in parts)

    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
        part = _condition(node.operand, topics)
        return lambda facts: not part(facts)

    if isinstance(node, ast.Compare) and isinstance(node.left, ast.Name):
        name = node.left.id
        if name not in COUNTERS:
            raise ValueError(f"unknown counter {name!r}")
        compare = COMPARISONS.get(type(node.ops[0]))
        limit = node.comparators[0]
        if len(node.ops) != 1 or compare is None:
            raise ValueError("use a single comparison per counter")
        if (
            not isinstance(limit, ast.Constant)
            or type(limit.value) is not int
            or limit.value < 0
        ):
            raise ValueError("expected a nonnegative integer threshold")
        topics.add(name)
        return lambda facts: compare(facts[name], limit.value)

    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
        name = node.func.id
        if name not in QUERIES:
            raise ValueError(f"unknown query {name!r}")
        query = QUERIES[name]
        if node.keywords or len(node.args) != len(query.arguments):
            raise ValueError(f"expected {name}({', '.join(query.arguments)})")
        args = []
        for parameter, arg in zip(query.arguments, node.args, strict=True):
            if (
                not isinstance(arg, ast.Constant)
                or not isinstance(arg.value, str)
                or not arg.value.strip()
            ):
                raise ValueError(f"{parameter} must be a nonempty string literal")
            if parameter == "mode" and arg.value not in MODES:
                raise ValueError(f"unknown mode {arg.value!r}")
            args.append(arg.value)
        topics.add(query.topic)
        return lambda facts: query.check(facts[query.topic], *args)

    raise ValueError("expected a counter comparison or a listed query")


@dataclass(frozen=True)
class Milestone:
    id: str
    name: str
    when: str
    topics: frozenset[str]
    matches: Predicate


def load_packs(paths: Iterable[Path]) -> dict[str, Milestone]:
    rules = {}
    for path in paths:
        context = str(path)
        try:
            with path.open("rb") as source:
                pack = tomllib.load(source)
            entries = pack.get("milestone")
            if (
                set(pack) != {"milestone"}
                or not isinstance(entries, list)
                or not entries
            ):
                raise ValueError("expected one or more [[milestone]] entries")
            for index, entry in enumerate(entries, start=1):
                context = f"{path} entry {index}"
                if not isinstance(entry, dict) or set(entry) != {"id", "name", "when"}:
                    raise ValueError("expected id, name and when")
                if not all(isinstance(v, str) and v.strip() for v in entry.values()):
                    raise ValueError("all fields must be nonempty strings")
                key = entry["id"]
                if not re.fullmatch(r"[a-z0-9]+(?:[._-][a-z0-9]+)*", key):
                    raise ValueError(f"invalid milestone id {key!r}")
                context = f"{path} [{key}]"
                if key in rules:
                    raise ValueError("duplicate milestone id")
                expression = entry["when"]
                if len(expression) > 1024:
                    raise ValueError("condition exceeds 1024 characters")
                topics = set()
                test = _condition(ast.parse(expression, mode="eval").body, topics)
                rules[key] = Milestone(
                    key, entry["name"], expression, frozenset(topics), test
                )
        except (ValueError, SyntaxError, RecursionError) as error:
            raise ValueError(f"{context}: {error}") from error
    return rules
