"""Independent post-run reconciliation of native busy-merge dispatch receipts.

Host timing and worker assignments stay outside the canonical traffic history.
The Python one-worker execution supplies independent motion and ledger evidence.
"""

import json
from math import isclose, isfinite

from busy_flow import Run


class ReservationMismatch(ValueError):
    def __init__(self, step, slot):
        super().__init__(f"Lane claim differs at {step}:{slot}")
        self.step = step
        self.slot = slot


def _require(condition, message):
    if not condition:
        raise ValueError(message)


def _number(value):
    return type(value) in (int, float) and isfinite(value)


def audit(policy, records, sidecar, *, reference=None):
    """Validate complete turns and receipts; return ownership and ledger counts."""
    _require(policy in ("one", "fixed", "shifted"), "Unknown policy")
    _require(bool(records), "Missing canonical turns")
    if reference is None:
        reference = Run("one", records[0]["seed"], benchmark=False)
        expected_records = [json.loads(row) for row in reference.turns()]
        _require(records == expected_records, "Canonical traffic differs from Python")
    # The viewer supplies its already byte-checked one-worker run.
    _require(
        reference.seed == records[0]["seed"]
        and len(reference.team.frames) == len(records),
        "Reference window differs",
    )
    workers = 1 if policy == "one" else 2
    _require(
        sidecar["policy"] == policy
        and type(sidecar["workers"]) is int
        and sidecar["workers"] == workers,
        "Incorrect worker configuration",
    )
    frames = sidecar["frames"]
    _require(len(frames) == len(records), "Incomplete receipt history")
    metrics = sidecar["metrics"]
    for key in (
        "worst_us",
        "tick",
        "count",
        "steps",
        "tail_steps",
        "tail_us",
        "elapsed_us",
    ):
        _require(type(metrics[key]) is int and metrics[key] >= 0, "Invalid timing")
    count, tail = divmod(len(frames), 12)
    _require(
        metrics["steps"] == 12
        and metrics["count"] == count
        and metrics["tail_steps"] == tail
        and metrics["tick"] < count
        and (tail != 0 or metrics["tail_us"] == 0)
        and metrics["elapsed_us"] >= max(metrics["worst_us"], metrics["tail_us"]),
        "Invalid full-tick timing window",
    )
    prior = {}
    starts = {}
    transfers = []
    claims = 0
    departed = set()
    for step, frame in enumerate(frames):
        # These constants intentionally do not come from the received boundary.
        cut = 180 if policy == "shifted" and step >= 239 else 420
        _require(
            type(frame["step"]) is int
            and frame["step"] == step
            and frame["boundary"] == cut,
            f"Incorrect boundary at {step}",
        )
        sample = records[step]["state"]["sample"]
        active = {car["slot"]: car for car in sample["vehicles"]}
        exits = {slot for slot, when in reference.exits.items() if when == step}
        rows = frame["receipts"]
        _require(all(type(r["slot"]) is int for r in rows), "Invalid slot")
        by_slot = {r["slot"]: r for r in rows}
        _require(
            len(by_slot) == len(rows)
            and by_slot.keys() == active.keys() | exits
            and not departed.intersection(by_slot)
            and prior.keys() <= by_slot.keys(),
            f"Missing, duplicate or retired receipt at {step}",
        )
        for event in sample["events"]:
            if event["event"] == "start":
                slot = event["slot"]
                starts[slot] = reference.team.frames[step - 1][slot].x if step else 0.0
        for slot, row in by_slot.items():
            physical = reference.team.frames[step][slot]
            owner = None if slot in exits else int(workers == 2 and physical.x >= cut)
            executor = prior.get(slot, 0)
            _require(
                row["id"] == physical.identity
                and type(row["decider"]) is int
                and type(row["executor"]) is int
                and row["decider"] == row["executor"] == executor
                and (
                    row["owner"] is None
                    if owner is None
                    else type(row["owner"]) is int and row["owner"] == owner
                )
                and _number(row["x"])
                and isclose(row["x"], physical.x, rel_tol=0, abs_tol=1e-9),
                f"Identity, phases, motion or ownership failed at {step}:{slot}",
            )
            if row["lanes"] != list(physical.lanes) or not all(
                type(n) is int for n in row["lanes"]
            ):
                raise ReservationMismatch(step, slot)
            start = starts.get(slot) if len(physical.lanes) == 2 else None
            _require(
                (
                    row["change_start"] is None
                    if start is None
                    else _number(row["change_start"])
                    and isclose(row["change_start"], start, rel_tol=0, abs_tol=1e-9)
                ),
                f"Lane-change start lost at {step}:{slot}",
            )
            _require(_number(row["speed"]) and row["speed"] >= 0, "Invalid speed")
            if slot in active:
                _require(
                    round(row["speed"], 7) == active[slot]["speed"], "Speed differs"
                )
                claims += len(row["lanes"]) == 2
            else:
                # The last stretch is straight. A following car can still
                # be accelerating when its rear crosses the finish line.
                previous = reference.team.frames[step - 1][slot]
                _require(
                    len(previous.lanes) == len(physical.lanes) == 1, "Mid-change exit"
                )
                _require(
                    isclose(
                        row["speed"], physical.x - previous.x, rel_tol=0, abs_tol=1e-9
                    ),
                    "Exit speed differs",
                )
            if owner is not None and executor != owner:
                transfers.append((step, slot))
        departed.update(exits)
        prior = {
            slot: row["owner"]
            for slot, row in by_slot.items()
            if row["owner"] is not None
        }
    expected_slots = sorted(reference.exits)
    _require(not prior and sorted(departed) == expected_slots, "Incomplete trip ledger")
    _require(
        sorted(slot for _, slot in transfers)
        == (expected_slots if workers == 2 else []),
        "Unexpected transfer ledger",
    )
    return {
        "transfers": transfers,
        "moved_slots": sorted(slot for step, slot in transfers if step == 239),
        "claims": claims,
        "completed": len(departed),
    }
