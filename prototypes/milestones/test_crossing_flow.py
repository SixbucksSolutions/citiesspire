"""Crossing conservation, deterministic replay and physical service checks."""

import itertools
import unittest
from collections import defaultdict

import crossing_flow as flow


class CrossingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.runs = {case: flow.run(42, case) for case in ("base", "wide", "gate")}

    def test_matched_identity_conservation_and_drain(self):
        reference = self.runs["base"].requests
        for result in self.runs.values():
            self.assertEqual(reference, result.requests)
            self.assertEqual(result.unserved, [])
            self.assertLess(result.frames[-1]["tick"], 200)
            done = set()
            for frame in result.frames:
                for trip in frame["departures"]:
                    self.assertNotIn(trip["id"], done)
                    self.assertIn(trip["route"], ("bay", "gate"))
                    self.assertLessEqual(trip["exit_step"], frame["tick"] * flow.STEPS)
                    done.add(trip["id"])
                visible = {v["id"] for v in frame["vehicles"]}
                arrived = {t["id"] for t in reference if t["arrival"] <= frame["tick"]}
                self.assertFalse(visible & done)
                self.assertEqual(visible | done, arrived)
            self.assertEqual(len(done), len(reference))
            self.assertEqual(result.frames[-1]["vehicles"], [])

    def test_bridge_headways_transit_and_no_passing(self):
        for result in self.runs.values():
            entered, exited = defaultdict(list), defaultdict(list)
            for frame in result.frames:
                for event in frame["events"]:
                    if event["event"] not in ("deck entered", "deck cleared"):
                        continue
                    key = (event["direction"], event["route"], event["lane"])
                    if event["event"] == "deck entered":
                        entered[key].append(event)
                    elif event["event"] == "deck cleared":
                        exited[key].append(event)
            kinds = {t["id"]: t["kind"] for t in result.requests}
            for key, admissions in entered.items():
                self.assertEqual(
                    [e["id"] for e in admissions], [e["id"] for e in exited[key]]
                )
                for previous, current in itertools.pairwise(admissions):
                    self.assertGreaterEqual(
                        current["step"] - previous["step"],
                        round(flow.HEADWAY[kinds[previous["id"]]] * flow.STEPS),
                    )
                for start, end in zip(admissions, exited[key], strict=True):
                    self.assertEqual(
                        end["step"] - start["step"], flow.DECK_TIME[key[1]] * flow.STEPS
                    )

    def test_bottleneck_moves_without_signal_edits(self):
        def count(case, stage):
            return sum(
                v["stage"] == stage for v in self.runs[case].frames[90]["vehicles"]
            )

        for case in ("wide", "gate"):
            self.assertEqual(
                self.runs["base"].layout["signal_plan"],
                self.runs[case].layout["signal_plan"],
            )
            self.assertLess(count(case, "waiting"), count("base", "waiting"))
            self.assertGreater(count(case, "downstream"), count("base", "downstream"))
        self.assertTrue(
            any(
                e["event"] == "upstream cleared"
                for f in self.runs["gate"].frames
                for e in f["events"]
            )
        )
        self.assertTrue(
            any(
                e.get("route") == "gate"
                for f in self.runs["gate"].frames
                for e in f["events"]
            )
        )

    def test_replay_and_input_unchanged(self):
        requests = flow.demand(42)
        result = flow.run(42, "gate", requests=requests)
        self.assertEqual(result, self.runs["gate"])
        self.assertEqual(requests, flow.demand(42))

    def test_disconnected_requests_are_explicit(self):
        result = flow.run(42, "gate", requests=flow.demand(42)[:4], outage=True)
        self.assertEqual(set(result.unserved), {t["id"] for t in result.requests})
        self.assertFalse(any(f["departures"] or f["vehicles"] for f in result.frames))
        self.assertEqual(result.frames[-1]["tick"], flow.TICKS)


if __name__ == "__main__":
    unittest.main()
