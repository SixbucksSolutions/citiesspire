"""Reject receipt corruption independently of the received ownership cutoff."""

import json
import unittest
from copy import deepcopy

from busy_flow import Run
from native_handoff_audit import audit


class NativeHandoffAuditTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.reference = Run("one", benchmark=False)
        cls.records = [json.loads(row) for row in cls.reference.turns()]

    def sidecar(self, policy):
        frames = []
        starts = {}
        prior = {}
        for step, original in enumerate(self.reference.team.frames):
            sample = self.reference.sample(step)
            active = {v["slot"]: v for v in sample["vehicles"]}
            for event in sample["events"]:
                if event["event"] == "start":
                    slot = event["slot"]
                    starts[slot] = self.reference.team.frames[step - 1][slot].x
            cut = 180 if policy == "shifted" and step >= 239 else 420
            rows = []
            for slot, row in original.items():
                owner = (
                    None if row.owner is None else int(policy != "one" and row.x >= cut)
                )
                speed = (
                    active[slot]["speed"]
                    if slot in active
                    else row.x - self.reference.team.frames[step - 1][slot].x
                )
                rows.append(
                    {
                        "slot": slot,
                        "id": row.identity,
                        "x": row.x,
                        "lanes": list(row.lanes),
                        "speed": speed,
                        "change_start": starts.get(slot)
                        if len(row.lanes) == 2
                        else None,
                        "decider": prior.get(slot, 0),
                        "executor": prior.get(slot, 0),
                        "owner": owner,
                    }
                )
            frames.append({"step": step, "boundary": cut, "receipts": rows})
            prior = {r["slot"]: r["owner"] for r in rows if r["owner"] is not None}
        count, tail = divmod(len(frames), 12)
        return {
            "policy": policy,
            "workers": 1 if policy == "one" else 2,
            "metrics": {
                "worst_us": 100,
                "tick": 0,
                "count": count,
                "steps": 12,
                "tail_steps": tail,
                "tail_us": 10 if tail else 0,
                "elapsed_us": 1000,
            },
            "frames": frames,
        }

    def test_all_policies(self):
        for policy in ("one", "fixed", "shifted"):
            with self.subTest(policy=policy):
                result = audit(policy, self.records, self.sidecar(policy))
                self.assertEqual(result["claims"], 776)
                self.assertEqual(result["completed"], 30)
                self.assertEqual(len(result["transfers"]), 0 if policy == "one" else 30)
                if policy == "shifted":
                    self.assertEqual(len(result["moved_slots"]), 9)

    def test_rear_clearance_need_not_be_at_full_speed(self):
        sidecar = self.sidecar("shifted")
        frame = sidecar["frames"][self.reference.exits[0]]
        car = next(r for r in frame["receipts"] if r["slot"] == 0)
        self.assertAlmostEqual(car["speed"], 3.12)
        car["speed"] = 3.5
        with self.assertRaisesRegex(ValueError, "Exit speed differs"):
            audit("shifted", self.records, sidecar)

    def test_corrupt_receipt_fields(self):
        baseline = self.sidecar("shifted")
        for field, value in (
            ("owner", 0),
            ("decider", 1),
            ("executor", 1),
            ("id", "vehicle_wrong"),
            ("lanes", [2]),
            ("x", 400),
            ("speed", 0),
            ("change_start", 0),
        ):
            with self.subTest(field=field):
                sidecar = deepcopy(baseline)
                row = next(
                    r for r in sidecar["frames"][239]["receipts"] if r["slot"] == 0
                )
                row[field] = value
                with self.assertRaises(ValueError):
                    audit("shifted", self.records, sidecar)

    def test_missing_duplicate_exit_and_boundary(self):
        baseline = self.sidecar("shifted")
        for fault in (
            "missing",
            "duplicate",
            "exit",
            "boundary",
            "timing",
            "truncated",
        ):
            with self.subTest(fault=fault):
                sidecar = deepcopy(baseline)
                frame = sidecar["frames"][239]
                if fault == "missing":
                    frame["receipts"].pop()
                elif fault == "duplicate":
                    frame["receipts"].append(deepcopy(frame["receipts"][0]))
                elif fault == "exit":
                    step = self.reference.exits[0]
                    next(
                        r for r in sidecar["frames"][step]["receipts"] if r["slot"] == 0
                    )["owner"] = 1
                elif fault == "boundary":
                    frame["boundary"] = 420
                elif fault == "timing":
                    sidecar["metrics"]["count"] += 1
                else:
                    sidecar["frames"].pop()
                with self.assertRaises(ValueError):
                    audit("shifted", self.records, sidecar)

    def test_altered_canonical_ledger(self):
        records = deepcopy(self.records)
        records[-1]["state"]["sample"]["outcomes"].pop()
        with self.assertRaises(ValueError):
            audit("one", records, self.sidecar("one"))


if __name__ == "__main__":
    unittest.main()
