"""Synthetic immutable forecasts exercise ETA timing and queue overlap."""

import json
import unittest
from dataclasses import replace

from city_feed import Bulletin, Detector, Segment
from detour import Observation
from signal_eta import score


def observation(*, eta=4, green="freeway", remaining=2, next_green=(3, 3), queue=0):
    segments = tuple(
        Segment(
            road,
            0.1,
            100,
            1,
            "green" if road == green else "red",
            (0, 0) if road == green else next_green,
            eta,
            2,
        )
        for road in ("freeway", "surface")
    )
    feed = Bulletin(
        10,
        9,
        segments,
        (Detector("surface", queue, bool(queue)),),
        green,
        remaining,
        remaining,
        "synthetic",
    )
    return Observation("car", 46, 10, 2, True, queue, 0, feed)


class EtaTests(unittest.TestCase):
    def test_red_now_green_by_arrival(self):
        result = score(observation())
        self.assertEqual(result["surface"]["wait"], 0)
        self.assertEqual(result["surface"]["base"], 4)

    def test_green_now_ends_before_arrival(self):
        result = score(observation())
        self.assertIsNone(result["freeway"]["wait"])
        self.assertEqual(result["freeway"]["total"], 100)

    def test_arrival_exactly_at_end_misses_green(self):
        self.assertIsNone(score(observation(eta=2))["freeway"]["wait"])

    def test_red_wait_overlaps_queue_discharge(self):
        result = score(observation(eta=1, queue=4))["surface"]
        self.assertEqual(result["wait"], 4)
        self.assertEqual(result["total"], 5)

    def test_queue_drains_before_arrival(self):
        self.assertEqual(score(observation(eta=5, queue=2))["surface"]["wait"], 0)

    def test_queue_spills_across_green(self):
        self.assertIsNone(score(observation(eta=1, queue=14))["surface"]["wait"])

    def test_arrival_after_first_red_forecast_green(self):
        self.assertIsNone(score(observation(eta=9))["surface"]["wait"])

    def test_bounded_range_midpoint(self):
        result = score(observation(eta=1, next_green=(2, 6)))["surface"]
        self.assertEqual(result["wait"], 3)

    def test_freeway_queue_shared_bridge_discharge(self):
        obs = observation(eta=1, remaining=8)
        assert obs.city_feed is not None
        obs = replace(
            obs,
            city_feed=replace(
                obs.city_feed, detectors=(Detector("freeway_left", 8, True),)
            ),
        )
        self.assertEqual(score(obs)["freeway"]["wait"], 3)

    def test_moving_speed_fallback_ignores_stopped_measurements(self):
        obs = observation()
        assert obs.city_feed is not None
        feed = obs.city_feed
        segments = tuple(replace(s, running_ticks=None) for s in obs.city_feed.segments)
        obs = replace(obs, city_feed=replace(feed, segments=segments))
        first = score(obs)
        segments = tuple(replace(s, speed=0, travel_ticks=999) for s in segments)
        obs = replace(obs, city_feed=replace(feed, segments=segments))
        for key, estimate in score(obs).items():
            self.assertEqual(first[key]["base"], estimate["base"])
            self.assertEqual(estimate["observed"], 999)
            self.assertIsNone(estimate["wait"])
            self.assertEqual(estimate["total"], 999)

    def test_missing_feed_is_finite_deterministic_and_json_safe(self):
        obs = replace(observation(), city_feed=None)
        first = score(obs)
        self.assertEqual(first, score(obs))
        json.dumps(first, allow_nan=False)
        for values in first.values():
            self.assertGreater(values["base"], 0)
            self.assertIsNone(values["wait"])
            self.assertEqual(values["total"], values["base"])

    def test_remote_stale_and_unbounded_predictions_fall_back(self):
        obs = observation(next_green=(2, None))
        self.assertIsNone(score(obs)["surface"]["wait"])
        for result in (
            score(observation(), local=False),
            score(replace(observation(), tick=11)),
        ):
            for link in result.values():
                self.assertIsNone(link["wait"])
                self.assertEqual(link["total"], link["observed"])


if __name__ == "__main__":
    unittest.main()
