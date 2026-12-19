"""Path traffic invariants and matched-demand checks."""

import itertools
import json
import unittest
from collections import Counter

from path_flow import Trial, demand
from path_rules import NORTH, SOUTH, Network


class PathFlowTests(unittest.TestCase):
    def test_seeded_replay_and_request_order(self):
        requests = demand(41)
        a = Trial(41, (SOUTH, NORTH), requests=requests)
        b = Trial(41, (SOUTH, NORTH), requests=list(reversed(requests)))
        self.assertEqual(json.dumps(a.frames), json.dumps(b.frames))
        self.assertEqual(a.outcomes, b.outcomes)
        self.assertEqual(a.requests, requests)
        self.assertNotEqual(demand(42), requests)
        network = Network()
        network.links = dict(reversed(list(network.links.items())))
        c = Trial(41, (SOUTH, NORTH), network=network, requests=requests)
        self.assertEqual(a.frames, c.frames)
        self.assertEqual(a.outcomes, c.outcomes)

    def test_every_seed_covers_all_ten_movements(self):
        expected = {
            ("s_in", "s_out"),
            ("n_in", "n_out"),
            ("e_in", "w_out"),
            ("w_in", "e_out"),
            ("s_in", "n_out"),
            ("n_in", "s_out"),
            ("e_in", "s_out"),
            ("w_in", "n_out"),
            ("s_in", "w_out"),
            ("n_in", "e_out"),
        }
        for seed in range(10):
            self.assertEqual(
                {(r["entry"], r["exit"]) for r in demand(seed)[:10]}, expected
            )

    def test_median_replanning_keeps_entered_history(self):
        trial = Trial(41, (SOUTH, NORTH))
        for slot, median, loop in ((0, "ba", "west_loop"), (1, "ab", "east_loop")):
            outcome = trial.outcomes[slot]
            self.assertEqual(outcome["status"], "completed")
            self.assertIn(loop, outcome["path"])
            self.assertNotIn(loop, outcome["planned"])
            event = next(
                event
                for frame in trial.frames
                for event in frame["events"]
                if event["slot"] == slot and event["event"] == "replan"
            )
            self.assertEqual(event["current"], median)
            self.assertEqual(event["history"], [outcome["entry"]])
            self.assertTrue(
                trial.network.legal(
                    tuple(event["history"] + event["plan"]), (SOUTH, NORTH)
                )
            )
        for outcome in trial.outcomes.values():
            self.assertTrue(trial.network.legal(tuple(outcome["path"]), (SOUTH, NORTH)))

    def test_finite_storage_exclusive_crossings_and_spacing(self):
        trial = Trial(41, (SOUTH, NORTH))
        for frame in trial.frames:
            counts = Counter()
            positions = {}
            junctions = set()
            for car in frame["vehicles"]:
                if car["crossing"]:
                    junction = trial.network.links[car["link"]].end
                    self.assertNotIn(junction, junctions)
                    junctions.add(junction)
                    counts[car["next"]] += 1
                    if car["progress"] == 0:
                        positions.setdefault(car["link"], []).append(1.0)
                else:
                    counts[car["link"]] += 1
                    positions.setdefault(car["link"], []).append(car["progress"])
            for key, count in counts.items():
                self.assertLessEqual(count, trial.network.links[key].capacity)
            for key, values in positions.items():
                values.sort()
                for a, b in itertools.pairwise(values):
                    self.assertGreaterEqual(
                        b - a + 1e-8, 1 / trial.network.links[key].capacity
                    )
        self.assertGreater(trial.frames[-1]["counts"]["spillback"], 0)
        self.assertEqual(trial.frames[-1]["counts"]["completed"], len(trial.requests))

    def test_waiting_is_once_per_tick_and_through_traffic_queues(self):
        trial = Trial(41)
        for before, after in zip(trial.frames, trial.frames[1:], strict=False):
            self.assertEqual(
                after["counts"]["waiting"] - before["counts"]["waiting"],
                after["counts"]["queued"],
            )
        through = [
            o
            for o in trial.outcomes.values()
            if o["entry"] == "e_in" and o["exit"] == "w_out"
        ]
        self.assertTrue(through)
        self.assertTrue(any(o["wait"] > 0 for o in through))
        for outcome in trial.outcomes.values():
            if outcome["status"] == "completed":
                self.assertLessEqual(outcome["wait"], outcome["travel"])
        self.assertEqual(trial.at(-1), trial.frames[0])
        self.assertEqual(trial.at(9999), trial.frames[-1])

    def test_disconnected_destination_unserved(self):
        network = Network()
        del network.links["s_out"]
        trial = Trial(41, network=network)
        self.assertTrue(
            all(
                o["status"] == "unserved"
                for o in trial.outcomes.values()
                if o["exit"] == "s_out"
            )
        )
        self.assertEqual(trial.frames[-1]["counts"]["unfinished"], 0)


if __name__ == "__main__":
    unittest.main()
