"""Regressions for the physical map model, independent of Tk and the display rate."""

import unittest

from corridor import LENGTHS
from motion import GAP, STEPS, Body, TrafficFlow, choose_route
from traffic import City
from turn import Vehicle


def serial(work, items):
    return work(items)


def reverse(work, items):
    return work(items[7:]) + work(items[:7])


class MovementTests(unittest.TestCase):
    def test_profiles_and_stopping(self):
        car = Body(Vehicle(0, "us101", "car"), 30, 0)
        truck = Body(Vehicle(1, "us101", "truck"), 30, 0)
        self.assertLess(truck.rear, car.rear)
        self.assertGreater(car.move(100, "us101").speed, truck.move(100, "us101").speed)
        for body in (truck, car):
            speeds = []
            for _ in range(25):
                body = body.move(95, "us101")
                speeds.append(body.speed)
                self.assertLessEqual(body.front, 95)
            self.assertEqual((body.speed, body.front), (0, 95))
            self.assertGreater(max(speeds), speeds[-2])

    def test_route_choice_responds_to_queue(self):
        lanes = {"freeway": [], "surface": []}
        for kind in ("truck", "car"):
            self.assertEqual(choose_route(lanes, tuple(lanes), kind), "freeway")
        lanes["freeway"] = [
            Body(Vehicle(i, "us101", "car"), 160 - 16 * i, 0) for i in range(10)
        ]
        for kind in ("truck", "car"):
            self.assertEqual(choose_route(lanes, tuple(lanes), kind), "surface")

    def check_spacing(self, frame):
        for road, length in LENGTHS.items():
            lane = [body for link, body in frame.values() if link == road]
            limit = length
            for body in lane:
                self.assertTrue(0 <= body.front <= limit)
                limit = body.rear - GAP
                if body.rear < 0:
                    # A truck may still occupy space on the previous link.
                    previous = body.entering_from
                    for link, follower in frame.values():
                        if link == previous:
                            gap = LENGTHS[previous] + body.rear - follower.front
                            self.assertGreaterEqual(gap, GAP)

    def test_full_run_spillback_spacing_and_conservation(self):
        city, flow = City(42, interactive=True), TrafficFlow()
        city.build("surface")
        city.build("ramp")
        arrivals, finished, blocked, routes = set(), set(), set(), set()
        for tick in range(1, 61):
            if tick == 41:
                city.build("freeway")
            event = city.step(serial, flow=flow)
            arrivals.update(event["arrivals"])
            self.assertEqual(len(flow.frames), STEPS + 1)
            for frame in flow.frames:
                self.check_spacing(frame.bodies)
                for road, body in frame.bodies.values():
                    if tick < 41 and not body.speed and body.front > 80:
                        blocked.add(road)
                    if road in ("surface", "freeway"):
                        routes.add(road)
            if tick <= 5:
                self.assertFalse(event["crossings"])
            for trip in event["crossings"]:
                self.assertNotIn(trip["id"], finished)
                self.assertTrue(
                    any(
                        trip["id"] in f.bodies and f.bodies[trip["id"]][0] == "bridge"
                        for f in flow.frames
                    )
                )
                finished.add(trip["id"])
            for sample in flow.frames:
                departures = {trip.id for trip in sample.departures}
                self.assertTrue(departures.isdisjoint(sample.bodies))
                self.assertEqual(
                    len(sample.bodies) + sample.outside + len(departures),
                    len(city.waiting) + len(event["crossings"]),
                )
            pending = {trip.id for trip in city.waiting}
            self.assertEqual(arrivals - finished, pending)
            self.assertTrue(finished <= arrivals)
            end = flow.frames[-1]
            self.assertEqual(
                sum(map(len, flow.lanes.values())) + end.outside, len(pending)
            )
            self.assertEqual(end.outside, len(pending - end.bodies.keys()))
        self.assertTrue({"surface", "us101", "i280"} <= blocked)
        self.assertEqual(routes, {"surface", "freeway"})
        self.assertTrue(finished)

    def test_matching_inputs_match_every_substep_after_upgrade(self):
        first, second = City(13, interactive=True), City(13, interactive=True)
        a, b = TrafficFlow(), TrafficFlow()
        for tick in range(60):
            for city in (first, second):
                if tick == 0:
                    city.build("surface")
                if tick == 7:
                    city.build("ramp")
                if tick == 35:
                    city.build("freeway")
            self.assertEqual(first.step(serial, flow=a), second.step(reverse, flow=b))
            self.assertEqual(a.frames, b.frames)
            self.assertEqual(first.waiting, second.waiting)


if __name__ == "__main__":
    unittest.main()
