"""Offline reader for the six-process Rust commute. No traffic code runs here."""

import hashlib
import json
from pathlib import Path

# Independent pins for this fixed #0091 recording and #0093 save, including LF.
TURN_DIGEST = "f55440661c4de018baca9ec97cd92f338d9aed4f86091d12f8f0d63bff2dd978"
SAVE_DIGEST = "1402c61dfa9bcc8b26bf7fc392b1b7ab24a74b6e705bbcf03235ef93bd46af0b"
AFTER, LAST = 418, 1134
FULL_BYTES, PREFIX_BYTES = 5669878, 2034556
STAGES = {
    "one": (1, 0, LAST),
    "pair": (2, 0, LAST),
    "prefix_1": (1, 0, AFTER),
    "tail_2": (2, AFTER + 1, LAST),
    "prefix_2": (2, 0, AFTER),
    "tail_1": (1, AFTER + 1, LAST),
}
MODES = {"one": (1, 1), "two": (2, 2), "one_two": (1, 2), "two_one": (2, 1)}
HOLDS = {
    "Start": 0,
    "Mid-change": 402,
    "Save": 418,
    "Resume": 419,
    "Clear W4": 458,
    "Queue": 869,
    "Truck exit": 967,
    "Release": 980,
    "Final": 1134,
}


def positive(value):
    return type(value) is int and 0 < value < 2**63


def matches(row, **expected):
    # JSON booleans and floats can compare equal to integer counters.
    return all(type(row[k]) is int and row[k] == v for k, v in expected.items())


def load_summary(path):
    with path.open("rb") as f:
        raw = f.read(65537)
    if len(raw) > 65536:
        raise ValueError("Oversized run summary")
    try:
        data = json.loads(raw)
        if (
            data["schema"] != "citiesspire.commute.v1"
            or data["operation"] != "run"
            or data["passed"] is not True
            or not matches(data, after=AFTER, end=LAST)
        ):
            raise ValueError("A successful commute run is required")
        host = data["host"]
        if (
            host["build"] != "release"
            or any(
                not isinstance(host[k], str) or not host[k].isprintable()
                for k in ("os", "arch")
            )
            or host["cpu"] is not None
            and (not isinstance(host["cpu"], str) or not host["cpu"].isprintable())
            or host["parallelism"] is not None
            and not positive(host["parallelism"])
        ):
            raise ValueError("Invalid release host")
        if [r["stage"] for r in data["runs"]] != list(STAGES) or set(
            data["checks"]
        ) != set(STAGES) - {"one"}:
            raise ValueError("Incomplete worker comparison")
        for row in data["runs"]:
            key = row["stage"]
            workers, first, last = STAGES[key]
            if (
                not matches(
                    row, workers=workers, first=first, last=last, steps=last - first + 1
                )
                or not all(
                    positive(row[k]) for k in ("native_ns", "output_ns", "process_ns")
                )
                or row["native_ns"] + row["output_ns"] > row["process_ns"]
                or row["peak_kib"] is not None
                and not positive(row["peak_kib"])
            ):
                raise ValueError("Inconsistent stage or measurement")
            if key != "one":
                length = (
                    FULL_BYTES
                    if key == "pair"
                    else PREFIX_BYTES
                    if first == 0
                    else FULL_BYTES - PREFIX_BYTES
                )
                check = data["checks"][key]
                if (
                    check["passed"] is not True
                    or check["first"] is not None
                    or not matches(
                        check, bytes=length, matched=row["steps"], total=row["steps"]
                    )
                ):
                    raise ValueError("Incomplete native comparison")
    except (KeyError, TypeError, RecursionError) as e:
        raise ValueError("Invalid commute summary") from e
    return data


def read_bytes(path, size):
    with path.open("rb") as f:
        data = f.read(size + 1)
    if len(data) != size:
        raise ValueError(f"Unexpected length of {path.name}")
    return data


def load(root):
    report = load_summary(root / "summary.json")
    full = read_bytes(root / "one.jsonl", FULL_BYTES)
    if hashlib.sha256(full).hexdigest() != TURN_DIGEST:
        raise ValueError("Unexpected uninterrupted run")
    paths = {"one": full, "two": read_bytes(root / "two.jsonl", FULL_BYTES)}
    for prefix, tail, key in ((1, 2, "one_two"), (2, 1, "two_one")):
        checkpoint = read_bytes(root / f"save-{prefix}.json", 20714)
        if hashlib.sha256(checkpoint).hexdigest() != SAVE_DIGEST:
            raise ValueError("Checkpoint differs from the verified save")
        a = read_bytes(root / f"prefix-{prefix}.jsonl", PREFIX_BYTES)
        b = read_bytes(root / f"tail-{tail}.jsonl", FULL_BYTES - PREFIX_BYTES)
        paths[key] = a + b
    for mode, raw in paths.items():
        if raw != full:
            raise ValueError(f"Traffic mismatch in {mode}")
    return report, paths


class Study:
    seed = 42
    event = "native_corridor_frame"
    holds = HOLDS
    end = LAST

    def __init__(self, root):
        self.root = Path(root)
        self.report, self.sources = load(self.root)
        self.metrics = {r["stage"]: r for r in self.report["runs"]}
        self.slot = 101
        self.select("one_two")
        self.trips = {r["slot"]: r for r in self.setup()["demand"]}
        self.results = {r["slot"]: r for r in self.sample(LAST)["outcomes"]}

    def select(self, mode):
        if mode not in MODES:
            raise ValueError("Unknown commute schedule")
        # Each schedule reads its own output. A restart joins only at 418 / 419.
        self.lines = self.sources[mode].splitlines(keepends=True)
        self.mode = mode
        self.configs = {mode: self.setup()}

    def setup(self):
        return json.loads(self.lines[0])["setup"]

    def sample(self, step):
        if type(step) is not int or not 0 <= step <= LAST:
            raise ValueError("Invalid commute step")
        return json.loads(self.lines[step])["state"]["sample"]

    def payload(self, step):
        f = self.sample(step)
        phase = next(
            (
                k.lower().replace(" ", "_").replace("-", "_")
                for k, v in HOLDS.items()
                if v == step
            ),
            "motion",
        )
        data = dict(
            f["counts"],
            mode=self.mode,
            phase=phase,
            slot=self.slot,
            workers=MODES[self.mode][int(step > AFTER)],
            matched=LAST + 1,
            total=LAST + 1,
            passed=True,
            gate_open=f["receiver"]["open"],
            deck_queue=f["receiver"]["deck_queue"],
        )
        for who, slot in (("truck", 101), ("car", 0)):
            data[who + "_claims"] = next(
                (len(v["held"]) for v in f["vehicles"] if v["slot"] == slot), 0
            )
            data[who + "_done"] = step >= self.results[slot]["exit_step"]
        return data

    def verify(self, path):
        # Read the six native outputs and both checkpoint files again, then
        # compare the independent client recording, including the last LF.
        report, sources = load(self.root)
        if self.report != report or self.sources != sources:
            raise ValueError("Evidence changed since opening")
        expected = self.lines
        matched = 0
        with Path(path).open("rb") as saved:
            for row in expected:
                if saved.read(len(row)) != row:
                    break
                matched += 1
            passed = matched == len(expected) and not saved.read(1)
        return {"passed": passed, "matched": matched, "total": len(expected)}
