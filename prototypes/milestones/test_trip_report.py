"""Matched demand, actual completion substeps, and censored trip accounting."""

import unittest
from copy import deepcopy

from trip_report import compare_trips


def records(routes, completions, demand=None):
    identities = [
        {"id": k, "slot": i, "kind": "car", "origin": "us101"}
        for i, k in enumerate(routes)
    ]
    demand = demand or dict.fromkeys(routes, 1)
    ticks = []
    for tick in (1, 2):
        steps = []
        for step in (1, 2, 3, 4):
            steps.append(
                {
                    "departures": [
                        k
                        for k, end in completions.items()
                        if end and end[0] == tick and end[1] <= step
                    ],
                    "occupancy": {
                        v["id"]: {**v, "road": routes[v["id"]]}
                        for v in identities
                        if demand[v["id"]] <= tick
                        and (
                            not completions.get(v["id"])
                            or (tick, step) < completions[v["id"]]
                        )
                    },
                }
            )
        ticks.append(
            {
                "tick": tick,
                "choice": None,
                "steps": steps,
                "events": {
                    "arrivals": [k for k in routes if demand[k] == tick],
                    "crossings": [
                        v
                        for v in identities
                        if completions.get(v["id"]) and completions[v["id"]][0] == tick
                    ],
                },
                "waiting": [
                    v
                    for v in identities
                    if demand[v["id"]] <= tick
                    and (not completions.get(v["id"]) or completions[v["id"]][0] > tick)
                ],
            }
        )
    return ticks


class TripReportTests(unittest.TestCase):
    def test_actual_replay_early_warning_and_reverse(self):
        from replay import simulate
        from replay_inputs import suite

        cases = suite()
        late = simulate(cases[3], 1).ticks
        early = simulate(cases[2], 1).ticks
        forward = compare_trips(late, early)
        reverse = compare_trips(early, late)
        self.assertEqual(forward["groups"]["total"]["paired_completed"], 87)
        self.assertEqual(forward["groups"]["changed"]["gainers"], 1)
        self.assertEqual(reverse["groups"]["changed"]["losers"], 1)
        self.assertEqual(len(forward["unfinished"]), 3)
        self.assertAlmostEqual(forward["groups"]["total"]["net_saved"], 71 / 12)
        self.assertAlmostEqual(reverse["groups"]["total"]["net_saved"], -71 / 12)
        target = next(o for o in forward["outcomes"] if o["group"] == "changed")
        self.assertAlmostEqual(target["saved_ticks"], 8 / 12)
        self.assertEqual(target["baseline"]["completion_tick"], 35)
        self.assertEqual(target["baseline"]["completion_substep"], 1)
        self.assertEqual(target["candidate"]["completion_tick"], 34)
        self.assertEqual(target["candidate"]["completion_substep"], 5)

    def test_groups_both_switch_directions_and_actual_substeps(self):
        baseline = records(
            {"a": "freeway", "b": "surface", "c": "freeway", "d": "surface"},
            {"a": (2, 3), "b": (2, 2), "c": (2, 4), "d": (2, 3)},
        )
        candidate = records(
            {"a": "surface", "b": "freeway", "c": "freeway", "d": "surface"},
            {"a": (2, 1), "b": (2, 3), "c": (2, 4), "d": (2, 2)},
        )
        before = deepcopy((baseline, candidate))
        result = compare_trips(baseline, candidate)
        self.assertEqual((baseline, candidate), before)
        changed = result["groups"]["changed"]
        self.assertEqual(
            changed,
            {
                "paired_completed": 2,
                "gainers": 1,
                "losers": 1,
                "unchanged": 0,
                "ticks_gained": 0.5,
                "ticks_lost": 0.25,
                "net_saved": 0.25,
            },
        )
        self.assertEqual(result["groups"]["freeway"]["unchanged"], 1)
        self.assertEqual(result["groups"]["surface"]["ticks_gained"], 0.25)
        self.assertEqual(result["groups"]["total"]["net_saved"], 0.5)
        self.assertEqual(result["outcomes"][0]["baseline"]["completion_substep"], 3)

    def test_unfinished_in_one_or_both_runs_excluded(self):
        baseline = records(
            {"a": "freeway", "b": "freeway", "c": "surface"},
            {"a": (2, 3), "b": None, "c": None},
        )
        candidate = records(
            {"a": "freeway", "b": "freeway", "c": "surface"},
            {"a": None, "b": (2, 3), "c": None},
        )
        report = compare_trips(baseline, candidate)
        self.assertEqual(report["groups"]["total"]["paired_completed"], 0)
        self.assertEqual(len(report["unfinished"]), 3)
        self.assertEqual(report["unfinished"][0]["baseline_status"], "completed")
        self.assertEqual(report["unfinished"][1]["baseline_status"], "unfinished")
        self.assertTrue(all(v["saved_ticks"] is None for v in report["outcomes"]))

    def test_offmap_target_choice_and_demand_wait(self):
        baseline = records({"a": "freeway"}, {"a": None})
        candidate = deepcopy(baseline)
        for run, route in ((baseline, "freeway"), (candidate, "surface")):
            for tick in run:
                tick["choice"] = {"driver": "a", "route": route}
                for sample in tick["steps"]:
                    sample["occupancy"] = {}
        result = compare_trips(baseline, candidate)
        self.assertEqual(result["outcomes"][0]["group"], "changed")
        timed = records({"a": "freeway"}, {"a": (2, 3)})
        self.assertEqual(
            compare_trips(timed, timed)["outcomes"][0]["baseline"]["elapsed_ticks"],
            1.75,
        )

    def test_reject_mismatched_demand_identity_and_window(self):
        base = records({"a": "freeway"}, {"a": (2, 3)})
        variants = []
        kind = deepcopy(base)
        for tick in kind:
            for vehicle in tick["waiting"] + tick["events"]["crossings"]:
                vehicle["kind"] = "truck"
            for sample in tick["steps"]:
                for body in sample["occupancy"].values():
                    body["kind"] = "truck"
        variants.append(kind)
        variants.append(records({"a": "freeway"}, {"a": (2, 3)}, {"a": 2}))
        variants.extend((base[:1], base[1:], []))
        for candidate in variants:
            with self.subTest(candidate=candidate), self.assertRaises(ValueError):
                compare_trips(base, candidate)


if __name__ == "__main__":
    unittest.main()
