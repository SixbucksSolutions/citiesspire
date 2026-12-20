"""Load portable traffic inputs, replay them twice and diagnose one intervention."""

import argparse
import hashlib
import json
import sys
from copy import deepcopy
from itertools import zip_longest
from pathlib import Path

import fixture_diversion
import fixture_motion
import fixture_queue
from fixture_format import CASES, FIXTURES, SCHEMA, SEED, parse, read
from record_fields import first_field
from sim_identity import json_bytes

ADAPTERS = {
    "queue": fixture_queue,
    "merge": fixture_motion,
    "lane_choice": fixture_motion,
    "diversion": fixture_diversion,
}
# Accepted streams are independent of input generation. Do not refresh these
# automatically when a simulator changes. See docs/portable-cases.md.
REFERENCE = FIXTURES.parent / "references-v1.json"


def generate(case):
    """Expand the official inputs without executing the traffic model."""
    values = {
        "schema": SCHEMA,
        "case": case,
        "seed": SEED,
        "body": ADAPTERS[case].make(case, SEED),
    }
    return parse(json_bytes(values))


def load(path, expected_case=None):
    doc = read(path)
    if set(doc) != {"schema", "case", "seed", "body"} or doc["schema"] != SCHEMA:
        raise ValueError("Unsupported case schema or fields")
    case, seed = doc["case"], doc["seed"]
    if (
        not isinstance(case, str)
        or case not in CASES
        or (expected_case is not None and case != expected_case)
    ):
        raise ValueError("Unexpected traffic case")
    if type(seed) is not int or seed != SEED:
        raise ValueError("These v1 reference cases require seed 42")
    ADAPTERS[case].validate(case, seed, doc["body"])
    return doc


def run(doc):
    """The engine receives validated inputs. Reference bytes stay with the comparator."""
    return ADAPTERS[doc["case"]].run(doc["case"], doc["seed"], doc["body"])


def changed(doc):
    copy = deepcopy(doc)
    case = doc["case"]
    ADAPTERS[case].change(case, copy["body"])
    # Check the modified case through the same adapter contract as a disk input.
    ADAPTERS[case].validate(case, copy["seed"], copy["body"])
    return copy


def manifest(records):
    digest = hashlib.sha256()
    size = 0
    for row in records:
        digest.update(row)
        size += len(row)
    return {"records": len(records), "bytes": size, "sha256": digest.hexdigest()}


def difference(index, a, b, *, state_only=False):
    """Summarize one-based stream record and the scenario's own time coordinate."""
    left = json.loads(a) if a else None
    right = json.loads(b) if b else None
    present = left if left is not None else right
    if present is None:
        raise ValueError("Expected at least one committed record")
    tick = present["tick"]
    if state_only and left is not None and right is not None:
        if "state" in left:
            left, right = left["state"], right["state"]
            delta = first_field(left, right, "state")
        else:
            delta = first_field(left["steps"], right["steps"], "steps")
        if delta is None:
            return None
    else:
        delta = first_field(left, right)
    if left is None or right is None:
        delta = ("record", "present" if a else "absent", "present" if b else "absent")
    if delta is None:
        # Different spellings or signed zeros can parse as equal values.
        offset = next(i for i, (x, y) in enumerate(zip_longest(a, b)) if x != y)
        delta = (
            f"byte[{offset}]",
            a[offset : offset + 1].hex(),
            b[offset : offset + 1].hex(),
        )
    return {
        "record": index,
        "tick": tick,
        "field": delta[0],
        "before": delta[1],
        "after": delta[2],
    }


def compare(reference, other, *, effects=False):
    matched = 0
    first = state = None
    total = 0
    for total, (a, b) in enumerate(zip_longest(reference, other, fillvalue=b""), 1):
        if a == b:
            matched += 1
            continue
        if first is None:
            first = difference(total, a, b)
        if effects and state is None:
            state = difference(total, a, b, state_only=True)
    return {"matched": matched, "total": total, "first": first, "state_change": state}


class Suite:
    """The four input files can travel independently of their expected outputs."""

    def __init__(self, inputs=FIXTURES):
        self.inputs = Path(inputs)
        self.docs = {case: load(self.inputs / (case + ".json"), case) for case in CASES}
        self.streams = {}
        self.proof = None

    def replay(self):
        self.proof = None
        self.streams.clear()
        golden = read(REFERENCE)
        results = {}
        for case in CASES:
            path = self.inputs / (case + ".json")
            first = load(path, case)
            second = load(path, case)
            if (
                not json_bytes(first)
                == json_bytes(second)
                == json_bytes(self.docs[case])
            ):
                raise ValueError(f"{case} changed on disk. Reload the suite.")
            rows = tuple(run(first))
            repeat = compare(rows, run(second))
            measured = manifest(rows)
            accepted = golden[case] == measured
            passed = accepted and bool(rows) and repeat["first"] is None
            results[case] = {
                **measured,
                **repeat,
                "accepted": accepted,
                "passed": passed,
            }
            if passed:
                self.streams[case] = rows
        self.proof = {
            "cases": len(results),
            "runs": 2 * len(results),
            "records": sum(x["records"] for x in results.values()),
            "matched": sum(x["matched"] for x in results.values()),
            "total": sum(x["total"] for x in results.values()),
            "passed": all(x["passed"] for x in results.values()),
            "results": results,
        }
        return self.proof

    def intervene(self, case):
        if not self.proof or not self.proof["passed"]:
            raise ValueError("Verify the original cases before changing a copy")
        original = self.docs[case]
        modified = changed(original)
        field = first_field(original, modified)
        if field is None:
            raise ValueError("The experiment must change an input")
        delta = compare(self.streams[case], run(modified), effects=True)
        return {
            "case": case,
            "input": field[0],
            "before": field[1],
            "after": field[2],
            "changed": delta["first"] is not None and delta["state_change"] is not None,
            **delta,
        }

    def export(self, destination):
        """Create a new bundle. Refuse to overwrite an experiment or export a failed run."""
        if not self.proof or not self.proof["passed"]:
            raise ValueError("Only verified runs may be exported")
        dest = Path(destination)
        dest.mkdir()
        inputs = dest / "inputs"
        reference = dest / "reference"
        inputs.mkdir()
        reference.mkdir()
        for case in CASES:
            (inputs / (case + ".json")).write_bytes(json_bytes(self.docs[case]) + b"\n")
            with (reference / (case + ".jsonl")).open("xb") as out:
                out.writelines(self.streams[case])
        # Last write identifies a complete export.
        (reference / "index.json").write_bytes(
            json_bytes({k: manifest(self.streams[k]) for k in CASES}) + b"\n"
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--inputs",
        type=Path,
        default=FIXTURES,
        help="Directory containing all four input JSON files",
    )
    parser.add_argument("--export", type=Path, help="Create a new verified bundle")
    parser.add_argument(
        "--change",
        choices=CASES,
        help="Try one recorded intervention in a private copy",
    )
    parser.add_argument(
        "--run",
        type=Path,
        help="Run one case file and emit the canonical JSONL stream to stdout",
    )
    args = parser.parse_args()
    try:
        if args.run is not None:
            if args.export or args.change or args.inputs != FIXTURES:
                parser.error("--run reads one input file and takes no other options")
            sys.stdout.buffer.writelines(run(load(args.run)))
            return
        suite = Suite(args.inputs)
        result = dict(suite.replay())
        if result["passed"] and args.change:
            result["intervention"] = suite.intervene(args.change)
            result["passed"] = result["intervention"]["changed"]
        if result["passed"] and args.export:
            suite.export(args.export)
        print(json.dumps(result, indent=2, sort_keys=True, allow_nan=False))
        if not result["passed"]:
            raise SystemExit(1)
    except (ValueError, OSError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
