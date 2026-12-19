"""Callback substitution and the information boundary at the single fork."""

import unittest
from dataclasses import FrozenInstanceError

from detour import Decision, Observation, stock
from warning import EARLY_TICK, LATE_TICK, WarningFlow, make_city


def run(policy=stock, report=EARLY_TICK, *, automatic_closure=True):
    city = make_city()
    flow = WarningFlow(policy=policy, automatic_closure=automatic_closure)
    records = []
    for tick in range(1, 61):
        event = city.step(lambda work, items: work(items), flow=flow)
        records.append((event, tuple(flow.frames)))
        if tick == report:
            flow.warn(tick)
    return flow, records


class DetourTests(unittest.TestCase):
    def test_stock_and_explicit_stock_match(self):
        for report, route in ((EARLY_TICK, "surface"), (LATE_TICK, "freeway")):
            flow, records = run(report=report)
            swapped, swapped_records = run(
                lambda observation: stock(observation), report
            )
            self.assertEqual(flow.route, route)
            self.assertEqual(records, swapped_records)
            self.assertEqual(flow.decision, swapped.decision)

    def test_custom_policy_once_and_late_report_cannot_rewrite(self):
        observations = []

        def custom(observation):
            observations.append(observation)
            return Decision("surface", "custom visible queue rule")

        flow, _ = run(custom, LATE_TICK)
        self.assertEqual(len(observations), 1)
        observation = observations[0]
        self.assertEqual(observation.vehicle_id, flow.target_id)
        self.assertEqual((observation.slot, observation.tick), (60, 30))
        self.assertIsNone(observation.report_tick)
        self.assertFalse(observation.known_blocked)
        self.assertEqual(flow.route, "surface")
        self.assertIsNotNone(flow.departure_tick)
        with self.assertRaises(FrozenInstanceError):
            observation.surface_count = 100
        assert flow.decision is not None
        with self.assertRaises(FrozenInstanceError):
            flow.decision.route = "freeway"  # pyright: ignore[reportAttributeAccessIssue] - intentional runtime validation

    def test_stale_clear_report_does_not_reveal_actual_blockage(self):
        flow, _ = run(report=8)
        assert flow.observation is not None
        self.assertEqual(flow.observation.report_tick, 8)
        self.assertFalse(flow.observation.known_blocked)
        self.assertEqual(flow.route, "freeway")

    def test_counts_are_pre_motion_bodies(self):
        flow, records = run()
        previous = records[28][1][-1]
        assert flow.observation is not None
        self.assertEqual(
            flow.observation.surface_count,
            sum(road == "surface" for road, _ in previous.bodies.values()),
        )
        self.assertEqual(
            flow.observation.freeway_count,
            sum(road == "freeway" for road, _ in previous.bodies.values()),
        )

    def test_invalid_outputs_rejected(self):
        for result in (None, "surface", {"route": "surface"}):
            with self.subTest(result=result), self.assertRaises(TypeError):
                run(lambda observation, result=result: result)
        for route, reason in (("other", "reason"), ("surface", ""), ("freeway", 3)):
            with (
                self.subTest(route=route, reason=reason),
                self.assertRaises(ValueError),
            ):
                run(
                    lambda observation, route=route, reason=reason: Decision(
                        route,
                        reason,  # pyright: ignore[reportArgumentType] - intentional runtime validation
                    )
                )
        with self.assertRaises(TypeError):
            WarningFlow(policy=None)

    def test_no_eligible_target_no_call(self):
        flow = WarningFlow(policy=lambda observation: self.fail("no legal fork"))
        city = make_city()
        for _ in range(35):
            flow.advance((), select=None, roads=city.roads, capacity=2)
        self.assertIsNone(flow.decision)

    def test_stock_requires_timely_report(self):
        for tick, known, route in (
            (None, False, "freeway"),
            (28, True, "surface"),
            (30, True, "freeway"),
            (28, False, "freeway"),
        ):
            observation = Observation("driver", 60, 30, tick, known, 0, 0)
            self.assertEqual(stock(observation).route, route)


if __name__ == "__main__":
    unittest.main()
