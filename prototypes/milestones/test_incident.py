"""Substep safety and matched-run checks for the isolated incident."""

import unittest
from itertools import combinations, pairwise

from corridor import LENGTHS
from incident import (
    BLOCK_END,
    BLOCK_START,
    HOLD,
    MERGE,
    IncidentFlow,
    LaneBody,
    make_city,
)
from motion import GAP, PROFILES, STEPS
from turn import Vehicle


def run(block=True, verify=None, *, seed=42, actions=None):
    city, flow = make_city(seed), IncidentFlow()
    if actions is None:
        actions = {12: True, 36: False} if block else {}
    records = []
    previous = {}
    for tick in range(60):
        if tick in actions:
            flow.set_blocked(actions[tick])
        city.step(lambda work, items: work(items), flow=flow)
        if verify:
            verify.assertEqual(len(flow.frames), STEPS + 1)
        for sample in flow.frames[1:]:
            bodies: list[LaneBody] = []
            for _, body in sample.bodies.values():
                assert isinstance(body, LaneBody)
                bodies.append(body)
            if verify:
                verify.assertLessEqual(len(sample.departures), 2)
                for body in bodies:
                    profile = PROFILES[body.trip.kind]
                    verify.assertLess(body.front, LENGTHS["freeway"])
                    verify.assertGreaterEqual(body.speed, 0)
                    verify.assertLessEqual(body.speed, profile.top_speed)
                    verify.assertGreaterEqual(body.lateral, 0)
                    verify.assertLessEqual(body.lateral, 1)
                    if sample.blocked and (body.lane == 1 or body.lateral > 0):
                        verify.assertTrue(
                            body.front < BLOCK_START or body.rear > BLOCK_END
                        )
                    if body.trip.id in previous:
                        old = previous[body.trip.id]
                        verify.assertEqual(body.front - old.front, body.speed)
                        verify.assertLessEqual(
                            body.speed - old.speed, profile.acceleration
                        )
                        verify.assertLessEqual(old.speed - body.speed, profile.braking)
                        verify.assertLessEqual(abs(old.lateral - body.lateral), 0.25)
                for a, b in combinations(bodies, 2):
                    lanes_a = {0, 1} if 0 < a.lateral < 1 else {a.lane}
                    lanes_b = {0, 1} if 0 < b.lateral < 1 else {b.lane}
                    if lanes_a & lanes_b:
                        leader, follower = sorted((a, b), key=lambda body: -body.front)
                        verify.assertGreaterEqual(leader.rear - follower.front, GAP)
            previous = {b.trip.id: b for b in bodies}
        records.append((len(city.waiting), flow.frames[-1]))
    return records


class IncidentTests(unittest.TestCase):
    def test_substep_safety_both_runs(self):
        clean = run(False, self)
        incident = run(True, self)
        self.assertGreater(incident[35][0], clean[35][0])
        self.assertGreater(incident[35][1].merges, 0)
        self.assertGreater(incident[35][0], incident[59][0])
        self.assertFalse(incident[59][1].blocked)

    def test_clear_during_turn(self):
        flow = IncidentFlow()
        trip = Vehicle.seeded(42, 1, "us101", "truck")
        flow.bodies = [LaneBody(trip, MERGE + 1, 1, None, 1, 0.75)]
        flow._grant = trip.id
        flow.set_blocked(False)
        flow.advance((trip,), select=None, roads=None, capacity=2)
        bodies = [sample.bodies[trip.id][1] for sample in flow.frames]
        assert isinstance(bodies[-1], LaneBody)
        self.assertEqual(bodies[-1].lateral, 0)
        self.assertTrue(all(b.front > a.front for a, b in pairwise(bodies)))
        self.assertEqual(flow.merges, 1)

    def test_activation_waits_for_obstruction_to_clear(self):
        flow = IncidentFlow()
        trip = Vehicle.seeded(42, 1, "us101", "truck")
        flow.bodies = [LaneBody(trip, BLOCK_START + 5, 4, None, 1, 1)]
        flow.set_blocked(True)
        flow.advance((trip,), select=None, roads=None, capacity=2)
        self.assertFalse(flow.frames[1].blocked)
        self.assertTrue(flow.frames[-1].blocked)

    def test_stopped_heads_do_not_prevent_activation(self):
        records = run(verify=self, seed=1, actions={5: True})
        self.assertTrue(records[8][1].blocked)
        self.assertGreater(records[-1][1].merges, 0)

    def test_repeated_arbitrary_actions_across_seeds(self):
        actions = {
            5: True,
            6: True,
            15: False,
            16: False,
            18: True,
            30: False,
            33: True,
            48: False,
        }
        for seed in range(30):
            with self.subTest(seed=seed):
                records = run(verify=self, seed=seed, actions=actions)
                for requested in (5, 18, 33):
                    self.assertTrue(records[requested + 3][1].blocked)
                self.assertFalse(records[-1][1].blocked)

    def test_contested_grants_alternate(self):
        flow = IncidentFlow()
        flow.blocked = True
        grants = []
        for index in range(6):
            flow.bodies = [
                LaneBody(
                    Vehicle.seeded(42, index * 2 + lane, "us101", "truck"),
                    HOLD,
                    0,
                    None,
                    lane,
                    float(lane),
                )
                for lane in (0, 1)
            ]
            flow._choose()
            grants.append(next(b.lane for b in flow.bodies if b.trip.id == flow._grant))
        self.assertEqual(grants, [1, 0, 1, 0, 1, 0])

    def test_replay(self):
        self.assertEqual(run(), run())

    def test_clear_before_advance_cancels_request(self):
        city, flow = make_city(), IncidentFlow()
        flow.set_blocked(True)
        flow.set_blocked(False)
        city.step(lambda work, items: work(items), flow=flow)
        self.assertTrue(all(not frame.blocked for frame in flow.frames))


if __name__ == "__main__":
    unittest.main()
