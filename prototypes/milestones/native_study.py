"""Exact per-query and committed-byte audit of the optional native lookup."""

import json
from dataclasses import dataclass
from itertools import zip_longest
from typing import Any

import choice_study
import native_leader
from choice_flow import MODES, PythonLookup
from scaling_study import save_mismatch
from sim_identity import json_bytes


@dataclass(frozen=True, slots=True)
class Query:
    step: int
    slot: int
    lane: int
    leader: int | None
    positions: tuple = ()


class RecordingLookup:
    """Delegate the real live lookup and retain its ordered return values."""

    def __init__(self, lookup, queries, capture=False):
        self.lookup = lookup
        self.queries = queries
        self.step = 0
        self.capture = capture

    def begin_step(self, step, cars):
        self.step = step
        self.lookup.begin_step(step, cars)

    def update(self, body):
        self.lookup.update(body)

    def remove(self, body):
        self.lookup.remove(body)

    def find(self, body, cars, lane):
        positions = (
            tuple(
                (c.trip["slot"], c.x, tuple(c.lanes), c.trip["kind"], c.length)
                for c in cars
            )
            if self.capture and body.trip["slot"] == 0
            else ()
        )
        leader = self.lookup.find(body, cars, lane)
        self.queries.append(
            Query(
                self.step,
                body.trip["slot"],
                lane,
                None if leader is None else leader.trip["slot"],
                positions,
            )
        )
        return leader


def first_field(expected, actual, path=""):
    """Return the first exact structural difference, without numeric rounding."""
    if type(expected) is not type(actual):
        return path, expected, actual
    if isinstance(expected, dict):
        for key in sorted(expected.keys() | actual.keys()):
            name = f"{path}.{key}" if path else key
            if key not in expected or key not in actual:
                return name, expected.get(key), actual.get(key)
            found = first_field(expected[key], actual[key], name)
            if found:
                return found
    elif isinstance(expected, list):
        if len(expected) != len(actual):
            return f"{path}.length", len(expected), len(actual)
        for index, (a, b) in enumerate(zip(expected, actual, strict=True)):
            found = first_field(a, b, f"{path}[{index}]")
            if found:
                return found
    elif expected != actual:
        return path, expected, actual
    return None


def difference(a, b, step, backend) -> dict[str, Any]:
    found = first_field(json.loads(a) if a else None, json.loads(b) if b else None)
    field, expected, actual = found or ("bytes", list(a), list(b))
    mode = next((m for m in MODES if f".{m}." in f".{field}."), None)
    return {
        "step": step,
        "mode": mode,
        "field": field,
        "backend": backend,
        "expected": expected,
        "actual": actual,
    }


def query_values(query):
    if query is None:
        return None
    return {
        **{key: getattr(query, key) for key in ("step", "slot", "lane", "leader")},
        "positions": [
            {"slot": slot, "x": x, "lanes": list(lanes), "kind": kind, "length": length}
            for slot, x, lanes, kind, length in query.positions
        ],
    }


class Study:
    def __init__(self, seed=42, *, library=None):
        self.seed = seed
        self.library = native_leader.build() if library is None else library
        self.reference = choice_study.Study(seed)
        self.queries = {mode: [] for mode in MODES}
        self.native_queries = {mode: [] for mode in MODES}
        self.python = choice_study.Study(
            seed,
            lookup_factory=lambda mode: RecordingLookup(
                PythonLookup(), self.queries[mode], mode == "solo"
            ),
        )
        self.candidate = choice_study.Study(
            seed,
            lookup_factory=lambda mode: RecordingLookup(
                self.library.lookup(), self.native_queries[mode], mode == "solo"
            ),
        )
        first: dict[str, Any] | None = None
        retained = None
        first_key = None
        steps = matched_steps = 0
        for step, (a, b, c) in enumerate(
            zip_longest(
                self.reference.turns(),
                self.python.turns(),
                self.candidate.turns(),
                fillvalue=b"",
            )
        ):
            steps += 1
            matched_steps += a == b == c
            for backend, other in (("python", b), ("rust", c)):
                key = (step, 1, 0 if backend == "python" else 1, 0)
                if a != other and (first_key is None or key < first_key):
                    first = difference(a, other, step, backend)
                    first_key = key
                    retained = a, other
        queries = matched_queries = 0
        for mode in MODES:
            for index, (a, b) in enumerate(
                zip_longest(self.queries[mode], self.native_queries[mode])
            ):
                queries += 1
                matched_queries += a == b
                query_step = min(q.step for q in (a, b) if q is not None)
                key = (query_step, 0, MODES.index(mode), index)
                if a != b and (first_key is None or key < first_key):
                    expected = query_values(a)
                    actual = query_values(b)
                    field = first_field(expected, actual)
                    assert field is not None
                    first = {
                        "mode": mode,
                        "step": query_step,
                        "field": "query." + field[0],
                        "query": index,
                        "expected": field[1],
                        "actual": field[2],
                        "backend": "rust",
                    }
                    first_key = key
                    retained = json_bytes(expected), json_bytes(actual)
        if first is not None:
            assert retained is not None
            first.update(save_mismatch(*retained, first["step"]))
        self.result: dict[str, Any] = {
            "passed": first is None,
            "queries": queries,
            "matched_queries": matched_queries,
            "steps": steps,
            "matched_steps": matched_steps,
            "first_difference": first,
        }

    def turns(self):
        return self.reference.turns()

    def inject(self) -> dict[str, Any]:
        """Fault a private parsed copy, using the same exact comparison engine."""
        step = min(190, self.reference.end)
        original = next(row for index, row in enumerate(self.turns()) if index == step)
        altered = json.loads(original)
        # This synthetic scenario has live solo vehicles at the fixed probe step.
        vehicle = altered["state"]["sample"]["solo"]["vehicles"][0]
        vehicle["x"] += 1.0
        changed = json_bytes(altered) + b"\n"
        found = difference(original, changed, step, "test-copy")
        return {
            "step": step,
            "field": found["field"],
            "expected": found["expected"],
            "actual": found["actual"],
            "detected": original != changed,
        }
