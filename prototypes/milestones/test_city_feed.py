"""Current, local signal information, isolated price and route experiments."""

import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from connected import ConnectedFlow
from connected_study import study
from detour import stock
from playtest_events import PlaytestReader
from run_trace import RunTrace
from warning import make_city


class CityFeedTests(unittest.TestCase):
    def test_bulletin_and_queue_are_causal(self):
        observations = []

        def observe(info):
            observations.append(info)
            return stock(info)

        for publish in (False, True):
            observations.clear()
            flow = ConnectedFlow(
                42, percent=100, policy=observe, publish=publish, report_after=16
            )
            city = make_city()
            for tick in range(1, 61):
                before = tuple(flow.freeway.bodies) + tuple(flow.surface)
                city.step(lambda work, items: work(items), flow=flow)
                for obs in observations:
                    if publish:
                        self.assertIs(obs.city_feed, flow.city_feed)
                    else:
                        self.assertIsNone(obs.city_feed)
                observations.clear()
                if not publish:
                    self.assertIsNone(flow.city_feed)
                    continue
                b = flow.city_feed
                self.assertEqual((b.tick, b.measured_through), (tick, tick - 1))
                self.assertEqual(
                    sum(d.waiting for d in b.detectors),
                    sum(v.speed == 0 for v in before),
                )
                self.assertEqual(set(flow.forecasts), {v.trip.id for v in before})
                for road in b.segments:
                    if tick == 1:
                        self.assertIsNone(road.speed)
                    self.assertEqual(road.completed == 0, road.travel_ticks is None)
                    if road.completed:
                        assert (
                            road.running_ticks is not None
                            and road.travel_ticks is not None
                        )
                        self.assertLessEqual(road.running_ticks, road.travel_ticks)

    def test_signalized_replay_and_countdown(self):
        with TemporaryDirectory() as tmp:
            trace = RunTrace(42, True, Path(tmp))
            result = study(actuated=True, trace=trace)
            checkpoints = PlaytestReader(Path(tmp), trace.session_id).poll()
            self.assertEqual(len(checkpoints), 1)
            self.assertIn("connected_actuated=1", checkpoints[0])
            self.assertIn("connected_probe_slot=46", checkpoints[0])
            self.assertNotIn("forecast", checkpoints[0])
            assert trace.path is not None
            rows = [json.loads(line) for line in trace.path.read_bytes().splitlines()]
            for row in rows[1:-1]:
                self.assertTrue(row["matched"])
                self.assertIn("signal", row["reference"])
                self.assertEqual("city_feed" in row["reference"], row["feed"] == "city")
        frames = result["city"]["bulletins"]
        self.assertEqual(len(frames), 60)
        self.assertEqual(frames[29]["segments"][1]["next_green"], (2, 6))
        self.assertEqual(frames[33]["segments"][1]["next_green"], (2, 2))
        self.assertEqual(frames[34]["green"], None)
        self.assertEqual(frames[35]["green"], "surface")
        probe = result["city"]["probe"]
        driver = probe["trip"]["id"]
        self.assertEqual(frames[29]["drivers"][driver]["outlook"], "Waiting for green")
        self.assertEqual(frames[35]["drivers"][driver]["outlook"], "Fits minimum green")
        self.assertNotIn(driver, frames[36]["drivers"])
        self.assertEqual(probe["trip"]["saved_ticks"], 0)
        self.assertEqual(result["summary"]["matched_ticks"], 120)

    def test_estimated_delay_can_change_a_real_choice(self):
        r = study(43, actuated=True, workers=2)
        p = r["city"]["probe"]
        self.assertEqual(p["slot"], 46)
        self.assertEqual(p["trip"]["baseline"]["route"], "freeway")
        self.assertEqual(p["trip"]["candidate"]["route"], "surface")
        self.assertGreater(p["estimates"]["freeway"]["wait"], 0)
        self.assertAlmostEqual(p["trip"]["saved_ticks"], 20 / 12)
        self.assertEqual(
            r["summary"]["net_ticks"], r["report"]["groups"]["total"]["net_saved"]
        )

    def test_default_and_no_subscribers(self):
        original = study()
        self.assertNotIn("bulletins", original["city"])
        self.assertAlmostEqual(original["summary"]["net_ticks"], 65 / 12)
        r = study(actuated=True, percent=0)
        self.assertIsNone(r["city"]["probe"])
        self.assertEqual(r["summary"]["net_ticks"], 0)


if __name__ == "__main__":
    unittest.main()
