"""Physical occupancy and matched-demand checks for player-built traffic."""

import json
import unittest
from itertools import pairwise

import first_flow as f

ROUTES = {"us101": (340.0, 60.0, 560.0), "i280": (280.0, 48.0, 560.0)}


class FirstFlowTests(unittest.TestCase):
    def test_repeatable_matched_demand_and_accounting(self):
        frames = f.simulate(42, ROUTES)
        self.assertEqual(frames, f.simulate(42, ROUTES))
        self.assertEqual(frames, f.simulate(42, dict(reversed(list(ROUTES.items())))))
        json.dumps(frames)
        self.assertEqual(len(frames), f.TICKS * f.STEPS + 1)
        for routes in ({}, {"us101": ROUTES["us101"]}, ROUTES):
            for frame in f.simulate(42, routes):
                self.assertEqual(
                    frame["completed"] + frame["unfinished"] + frame["unserved"],
                    len(f.demand(42)),
                )
                self.assertTrue(
                    all(body["origin"] in routes for body in frame["vehicles"])
                )
        self.assertEqual(frames[-1]["completed"], len(f.demand(42)))

    def test_blocked_contenders_then_one_owner_and_recovery(self):
        frames = f.simulate(42, ROUTES)
        before = frames[f.RELEASE_TICK * f.STEPS - 1]
        self.assertIsNone(before["owner"])
        for origin, (approach, _, _) in ROUTES.items():
            self.assertTrue(
                any(
                    body["origin"] == origin and body["front"] == approach
                    for body in before["vehicles"]
                )
            )
        self.assertTrue(any(frame["owner"] is not None for frame in frames))
        for frame in frames:
            crossing = [
                body
                for body in frame["vehicles"]
                if body["front"] > ROUTES[body["origin"]][0]
                and body["rear"] <= sum(ROUTES[body["origin"]][:2])
            ]
            self.assertLessEqual(len(crossing), 1)
            if crossing:
                self.assertEqual(frame["owner"], crossing[0]["slot"])

    def test_whole_body_and_gap_reserved_before_entry(self):
        frames = f.simulate(42, ROUTES)
        for before, frame in pairwise(frames):
            old = {body["slot"]: body for body in before["vehicles"]}
            entrants = []
            for body in frame["vehicles"]:
                approach = ROUTES[body["origin"]][0]
                if (
                    body["slot"] in old
                    and old[body["slot"]]["front"] <= approach < body["front"]
                ):
                    entrants.append(body)
                    for other in frame["vehicles"]:
                        if other is body:
                            continue
                        boundary = sum(ROUTES[other["origin"]][:2])
                        if other["front"] >= boundary:
                            self.assertGreaterEqual(
                                other["rear"] - boundary, body["length"] + f.GAP - 1e-8
                            )
            self.assertLessEqual(len(entrants), 1)
        self.assertGreater(
            frames[-1]["waiting"], f.simulate(42, ROUTES, blocked=False)[-1]["waiting"]
        )

    def test_motion_boundaries_spacing_and_completion(self):
        for blocked in (False, True):
            frames = f.simulate(43, ROUTES, blocked=blocked)
            for before, after in pairwise(frames):
                previous = {body["slot"]: body for body in before["vehicles"]}
                current = {body["slot"]: body for body in after["vehicles"]}
                for slot, body in current.items():
                    if slot in previous:
                        distance = body["front"] - previous[slot]["front"]
                        self.assertGreaterEqual(distance, 0)
                        self.assertAlmostEqual(distance, body["speed"] / f.STEPS)
                        self.assertLessEqual(
                            previous[slot]["speed"] - body["speed"],
                            f.BRAKING / f.STEPS + 1e-8,
                        )
                        self.assertLessEqual(
                            distance, f.TOP_SPEED[body["kind"]] / f.STEPS + 1e-8
                        )
                for slot in previous.keys() - current.keys():
                    body = previous[slot]
                    self.assertGreaterEqual(
                        body["front"]
                        + f.TOP_SPEED[body["kind"]] / f.STEPS
                        - body["length"],
                        sum(ROUTES[body["origin"]]) - 1e-8,
                    )
                bodies = after["vehicles"]
                for origin in ROUTES:
                    lane = sorted(
                        (body for body in bodies if body["origin"] == origin),
                        key=lambda body: body["front"],
                    )
                    for rear, front in pairwise(lane):
                        self.assertGreaterEqual(
                            front["rear"] - rear["front"], f.GAP - 1e-8
                        )
                exit_lane = sorted(
                    (
                        body
                        for body in bodies
                        if body["front"] >= sum(ROUTES[body["origin"]][:2])
                    ),
                    key=lambda body: body["front"] - sum(ROUTES[body["origin"]][:2]),
                )
                for rear, front in pairwise(exit_lane):
                    rear_nose = rear["front"] - sum(ROUTES[rear["origin"]][:2])
                    front_tail = front["rear"] - sum(ROUTES[front["origin"]][:2])
                    self.assertGreaterEqual(front_tail - rear_nose, f.GAP - 1e-8)

    def test_late_guidance_lock_through_rear_for_both_routes_and_sizes(self):
        frames = f.simulate(42, ROUTES)
        covered = set()
        for before, frame in pairwise(frames):
            for body in frame["vehicles"]:
                approach, box, _ = ROUTES[body["origin"]]
                self.assertEqual(body["lane"], 1)
                if body["front"] > approach + box >= body["rear"]:
                    self.assertEqual(frame["owner"], body["slot"])
                    self.assertGreater(frame["locked"], 0)
                    covered.add((body["origin"], body["kind"]))
        self.assertEqual(frames[-1]["locked"], len(f.demand(42)))
        self.assertEqual(
            covered, {(origin, kind) for origin in ROUTES for kind in f.LENGTHS}
        )


if __name__ == "__main__":
    unittest.main()
