"""Matched fork reports, physical queues and deterministic safety checks."""

import unittest
from itertools import combinations

from corridor import LENGTHS
from incident import BLOCK_END, BLOCK_START, LaneBody
from motion import GAP, PROFILES, STEPS
from warning import EARLY_TICK, FORK_TICK, LATE_TICK, WarningFlow, make_city


def run(report, seed=42, verify=None):
    city, flow = make_city(seed), WarningFlow(seed)
    records, arrivals, departed = [], [], set()
    previous = {}
    for tick in range(1, 61):
        event = city.step(lambda work, items: work(items), flow=flow)
        arrivals.extend(event["arrivals"])
        departed.update(v["id"] for v in event["crossings"])
        if tick == report:
            flow.warn(tick)
        if verify:
            verify.assertEqual(len(flow.frames), STEPS + 1)
            verify.assertEqual(len(arrivals), len(city.waiting) + len(departed))
            for sample in flow.frames[1:]:
                verify.assertLessEqual(len(sample.departures), 2)
                verify.assertEqual(
                    len(sample.bodies) + sample.outside + len(sample.departures),
                    len(city.waiting) + len(event["crossings"]),
                )
                for ident, (road, body) in sample.bodies.items():
                    profile = PROFILES[body.trip.kind]
                    verify.assertLess(body.front, LENGTHS[road])
                    verify.assertGreaterEqual(body.rear, 0)
                    verify.assertGreaterEqual(body.speed, 0)
                    verify.assertLessEqual(
                        body.speed, 6 if road == "surface" else profile.top_speed
                    )
                    if ident in previous:
                        old = previous[ident][1]
                        verify.assertEqual(body.front - old.front, body.speed)
                        verify.assertLessEqual(
                            body.speed - old.speed, profile.acceleration
                        )
                        verify.assertLessEqual(old.speed - body.speed, profile.braking)
                    if (
                        isinstance(body, LaneBody)
                        and sample.blocked
                        and body.lateral > 0
                    ):
                        verify.assertTrue(
                            body.front < BLOCK_START or body.rear > BLOCK_END
                        )
                for (road_a, a), (road_b, b) in combinations(sample.bodies.values(), 2):
                    if road_a != road_b:
                        continue
                    occupied_a = (
                        {0, 1}
                        if isinstance(a, LaneBody) and 0 < a.lateral < 1
                        else {getattr(a, "lane", 0)}
                    )
                    occupied_b = (
                        {0, 1}
                        if isinstance(b, LaneBody) and 0 < b.lateral < 1
                        else {getattr(b, "lane", 0)}
                    )
                    if occupied_a & occupied_b:
                        leader, follower = sorted((a, b), key=lambda body: -body.front)
                        verify.assertGreaterEqual(leader.rear - follower.front, GAP)
                previous = sample.bodies
        records.append((event, tuple(flow.frames)))
    return flow, records, arrivals


class WarningTests(unittest.TestCase):
    def test_matched_seed42_reports(self):
        early, early_records, early_arrivals = run(EARLY_TICK, verify=self)
        late, late_records, late_arrivals = run(LATE_TICK, verify=self)
        self.assertEqual(early_arrivals, late_arrivals)
        self.assertEqual(len(early_arrivals), 90)
        self.assertEqual(early_records[: FORK_TICK - 1], late_records[: FORK_TICK - 1])
        self.assertEqual(early.target_id, late.target_id)
        self.assertEqual((early.arrival_tick, late.arrival_tick), (30, 30))
        self.assertEqual((early.route, late.route), ("surface", "freeway"))
        assert early.departure_tick is not None
        assert late.departure_tick is not None
        self.assertLess(early.departure_tick, late.departure_tick)
        for flow, records in ((early, early_records), (late, late_records)):
            self.assertIn(flow.departure_substep, range(1, STEPS + 1))
            assert flow.departure_tick is not None
            assert flow.departure_substep is not None
            frames = records[flow.departure_tick - 1][1]
            self.assertNotIn(
                flow.target_id,
                [t.id for t in frames[flow.departure_substep - 1].departures],
            )
            self.assertIn(
                flow.target_id,
                [t.id for t in frames[flow.departure_substep].departures],
            )
        self.assertGreater(late_records[29][1][-1].queued, 0)
        self.assertTrue(
            any(
                body.speed == 0
                for _, frames in early_records
                for frame in frames
                for road, body in frame.bodies.values()
                if road == "surface"
            )
        )
        self.assertFalse(early.requested)
        self.assertFalse(early.blocked)
        self.assertGreater(early.merges, 0)

    def test_safety_and_replay_across_seeds(self):
        for seed in (1, 7, 42, 91):
            for report in (EARLY_TICK, LATE_TICK):
                with self.subTest(seed=seed, report=report):
                    first = run(report, seed, self)
                    second = run(report, seed)
                    self.assertEqual(first[1:], second[1:])
                    self.assertIsNotNone(first[0].departure_tick)

    def test_late_report_does_not_change_committed_route(self):
        flow, _, _ = run(LATE_TICK)
        self.assertEqual(flow.report_tick, LATE_TICK)
        self.assertEqual(flow.route, "freeway")
        with self.assertRaises(ValueError):
            flow.warn(1)

    def test_old_all_clear_does_not_expose_the_current_incident(self):
        flow, _, _ = run(8)
        self.assertFalse(flow.reported_block)
        self.assertEqual(flow.route, "freeway")


if __name__ == "__main__":
    unittest.main()
