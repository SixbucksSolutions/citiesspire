"""Matched two-way demand, physical lane occupancy and directional accounting."""

import unittest
from itertools import pairwise

import first_flow as f

ROUTES = {
    "us101": (340.0, 60.0, 560.0),
    "i280": (280.0, 48.0, 560.0),
    "to_us101": (560.0, 60.0, 340.0),
    "to_i280": (560.0, 48.0, 280.0),
}


class RegionalFlowTests(unittest.TestCase):
    def test_matched_demand_and_directional_accounting(self):
        demand = f.demand(42, two_way=True)
        self.assertEqual(len({trip["id"] for trip in demand}), 24)
        for route in ROUTES:
            for kind in f.LENGTHS:
                self.assertEqual(
                    sum(t["route"] == route and t["kind"] == kind for t in demand), 3
                )
        for routes in (
            {},
            ROUTES,
            {"us101": ROUTES["us101"]},
            {k: v for k, v in ROUTES.items() if k.startswith("to_")},
        ):
            frames = f.simulate(42, routes, two_way=True)
            departed = set()
            for frame in frames:
                departed.update(d["slot"] for d in frame["departures"])
                active = {v["slot"] for v in frame["vehicles"]}
                step = frame["tick"] * f.STEPS + frame["substep"]
                self.assertEqual(frame["requested"], 24)
                for key, counters in frame["groups"].items():
                    self.assertEqual(counters["requested"], 6)
                    self.assertEqual(
                        counters["completed"]
                        + counters["unfinished"]
                        + counters["unserved"],
                        6,
                    )
                    self.assertGreaterEqual(counters["peak"], counters["queued"])
                    stopped = sum(
                        v["direction"] + "_" + v["kind"] == key and v["speed"] == 0
                        for v in frame["vehicles"]
                    )
                    pending = sum(
                        t["direction"] + "_" + t["kind"] == key
                        and t["arrival"] * f.STEPS <= step
                        and t["route"] in routes
                        and t["slot"] not in active | departed
                        for t in demand
                    )
                    self.assertEqual(counters["queued"], stopped + pending)
                for field in (
                    "completed",
                    "unfinished",
                    "unserved",
                    "queued",
                    "waiting",
                ):
                    self.assertAlmostEqual(
                        sum(g[field] for g in frame["groups"].values()), frame[field]
                    )
                self.assertTrue(all(v["route"] in routes for v in frame["vehicles"]))
            self.assertEqual(frames[-1]["unfinished"], 0)
            self.assertEqual(
                frames[-1]["completed"], sum(t["route"] in routes for t in demand)
            )
        south = f.simulate(
            42, {k: v for k, v in ROUTES.items() if k.startswith("to_")}, two_way=True
        )[-1]
        self.assertEqual(south["groups"]["north_car"]["unserved"], 6)
        self.assertEqual(south["groups"]["north_car"]["waiting"], 0)

    def test_replay_and_physical_occupancy(self):
        for blocked in (False, True):
            frames = f.simulate(42, ROUTES, blocked=blocked, two_way=True)
            self.assertEqual(
                frames,
                f.simulate(
                    42,
                    dict(reversed(list(ROUTES.items()))),
                    blocked=blocked,
                    two_way=True,
                ),
            )
            departures = []
            for before, frame in pairwise(frames):
                old = {v["slot"]: v for v in before["vehicles"]}
                crossing = []
                for vehicle in frame["vehicles"]:
                    approach, box, _ = ROUTES[vehicle["route"]]
                    self.assertEqual(vehicle["lane"], 1)
                    if (
                        approach < vehicle["front"]
                        and vehicle["rear"] <= approach + box
                    ):
                        crossing.append(vehicle["slot"])
                        self.assertEqual(frame["owner"], vehicle["slot"])
                    if vehicle["slot"] in old:
                        previous = old[vehicle["slot"]]
                        self.assertAlmostEqual(
                            vehicle["front"] - previous["front"],
                            vehicle["speed"] / f.STEPS,
                        )
                        self.assertGreaterEqual(vehicle["speed"], 0)
                        self.assertLessEqual(
                            previous["speed"] - vehicle["speed"],
                            f.BRAKING / f.STEPS + 1e-8,
                        )
                        self.assertLessEqual(
                            vehicle["speed"] - previous["speed"],
                            f.ACCELERATION[vehicle["kind"]] / f.STEPS + 1e-8,
                        )
                self.assertLessEqual(len(crossing), 1)
                for origin in ("us101", "i280", "bridge"):
                    lane = sorted(
                        (
                            v
                            for v in frame["vehicles"]
                            if v["origin"] == origin
                            and v["rear"] <= ROUTES[v["route"]][0]
                        ),
                        key=lambda v: v["front"],
                    )
                    for rear, front in pairwise(lane):
                        self.assertGreaterEqual(
                            front["rear"] - rear["front"], f.GAP - 1e-8
                        )
                for destination in ("us101", "i280", "bridge"):
                    lane = sorted(
                        (
                            v
                            for v in frame["vehicles"]
                            if v["destination"] == destination
                            and v["front"] >= sum(ROUTES[v["route"]][:2])
                        ),
                        key=lambda v: v["front"] - sum(ROUTES[v["route"]][:2]),
                    )
                    for rear, front in pairwise(lane):
                        self.assertGreaterEqual(
                            front["rear"]
                            - sum(ROUTES[front["route"]][:2])
                            - rear["front"]
                            + sum(ROUTES[rear["route"]][:2]),
                            f.GAP - 1e-8,
                        )
                for departure in frame["departures"]:
                    vehicle = old[departure["slot"]]
                    self.assertEqual(departure["id"], vehicle["id"])
                    self.assertGreaterEqual(
                        departure["rear"], sum(ROUTES[vehicle["route"]])
                    )
                    self.assertLessEqual(
                        departure["rear"] + vehicle["length"] - vehicle["front"],
                        f.TOP_SPEED[vehicle["kind"]] / f.STEPS + 1e-8,
                    )
                    departures.append(departure["id"])
            self.assertEqual(len(departures), 24)
            self.assertEqual(len(set(departures)), 24)

    def test_shared_approach_requires_consistent_geometry(self):
        routes = dict(ROUTES, to_i280=(559.0, 48.0, 280.0))
        with self.assertRaises(ValueError):
            f.simulate(42, routes, two_way=True)


if __name__ == "__main__":
    unittest.main()
