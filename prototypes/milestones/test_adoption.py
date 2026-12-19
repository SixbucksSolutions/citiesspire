"""Guidance subscriptions, single route commitments and shared road safety."""

import unittest
from dataclasses import FrozenInstanceError
from unittest.mock import patch

from adoption import AdoptionFlow
from detour import Decision
from test_warning import run as warning_run


def run(percent, seed=42, verify=None):
    with patch(
        "test_warning.WarningFlow", lambda seed: AdoptionFlow(seed, percent=percent)
    ):
        flow, records, arrivals = warning_run(28, seed, verify)
        assert isinstance(flow, AdoptionFlow)
        return flow, records, arrivals


class AdoptionTests(unittest.TestCase):
    def test_exact_nested_seeded_cohorts_and_replay(self):
        for seed in (1, 7, 42, 91):
            cohorts = []
            for percent, count in ((0, 0), (30, 27), (100, 90)):
                with self.subTest(seed=seed, percent=percent):
                    first = run(percent, seed, self)
                    second = run(percent, seed)
                    flow = first[0]
                    self.assertEqual(len(flow.decisions), 90)
                    self.assertEqual(
                        sum(d.guided for d in flow.decisions.values()), count
                    )
                    self.assertEqual(first[1:], second[1:])
                    self.assertEqual(flow.decisions, second[0].decisions)
                    cohorts.append(flow.guided_ids)
                    for d in flow.decisions.values():
                        self.assertEqual(d.tick, d.slot // 2)
                        self.assertEqual(d.warned, d.guided and 29 <= d.tick <= 36)
                        self.assertEqual(
                            d.original, "surface" if d.slot % 8 == 0 else "freeway"
                        )
                        self.assertEqual(d.route, "surface" if d.warned else d.original)
                    with self.assertRaises(FrozenInstanceError):
                        next(iter(flow.decisions.values())).route = "freeway"
            self.assertLessEqual(cohorts[0], cohorts[1])
            self.assertLessEqual(cohorts[1], cohorts[2])

    def test_policy_called_once_and_original_surface_is_preserved(self):
        calls = []

        def policy(observation):
            calls.append(observation.vehicle_id)
            return Decision("freeway", "test")

        flow = AdoptionFlow(percent=100, policy=policy)
        from warning import make_city

        city = make_city()
        for _ in range(60):
            city.step(lambda work, items: work(items), flow=flow)
        self.assertEqual(len(calls), len(set(calls)))
        self.assertEqual(
            len(calls), sum(d.original == "freeway" for d in flow.decisions.values())
        )
        self.assertTrue(
            all(
                d.route == "surface"
                for d in flow.decisions.values()
                if d.original == "surface"
            )
        )

    def test_guidance_changes_shared_traffic_for_unguided_trips(self):
        baseline, guided = run(0), run(30)

        def crossings(records):
            return {
                c["id"]: tick
                for tick, (event, _) in enumerate(records, 1)
                for c in event["crossings"]
            }

        before, after = crossings(baseline[1]), crossings(guided[1])
        common = before.keys() & after.keys() - guided[0].guided_ids
        self.assertTrue(any(before[t] != after[t] for t in common))

    def test_manual_incident_and_warning_reproduce_automatic_run(self):
        from adoption import make_city

        for percent in (0, 30, 100):
            city, flow = make_city(), AdoptionFlow(percent=percent)
            flow.automatic_closure = False
            records = []
            for tick in range(1, 61):
                event = city.step(lambda work, items: work(items), flow=flow)
                records.append((event, tuple(flow.frames)))
                if tick == 12:
                    flow.freeway.set_blocked(True)
                elif tick == 28:
                    flow.warn(28)
                elif tick == 36:
                    flow.freeway.set_blocked(False)
            automatic = run(percent)
            self.assertEqual(records, automatic[1])
            self.assertEqual(flow.decisions, automatic[0].decisions)

    def test_invalid_percent_and_policy(self):
        for percent in (-1, 1, 29, 31, 101, True, None):
            with self.assertRaises(ValueError):
                AdoptionFlow(percent=percent)  # pyright: ignore[reportArgumentType] - intentional runtime validation
        with self.assertRaises(TypeError):
            AdoptionFlow(policy=None)


if __name__ == "__main__":
    unittest.main()
