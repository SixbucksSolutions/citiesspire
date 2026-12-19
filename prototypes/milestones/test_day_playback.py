"""Report selection must never alter committed study records."""

import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

from click_labels import LABELS
from day_playback import Playback, records
from demo_clicks import _label, _snapshot
from playtest_events import PlaytestReader
from sim_identity import json_bytes
from turn_export import records as exported


class FakeStudy:
    seed = 42
    end = 96
    samples = tuple(i * 900 for i in range(97))

    def __init__(self):
        metrics = SimpleNamespace(
            count=10, mean=12.5, travel=7500, before=300, after=200
        )
        frame = SimpleNamespace(completed=10, outside=0, before=2, after=3, on_road=5)
        self.cases = {
            (d, n): SimpleNamespace(
                frames=(frame,) * 97, groups=dict.fromkeys(("am", "pm", "day"), metrics)
            )
            for d in ("west", "east")
            for n in range(1, 7)
        }

    def inputs(self):
        return {"version": 1}

    def layout(self):
        return {"world": "bay-workday"}

    def frames(self):
        for second in self.samples:
            yield {"second": second, "upstream": 2}

    def summary(self):
        return {"audit": "complete", "travel": 7500}


class PlaybackTest(unittest.TestCase):
    def test_export_selection_and_summary(self):
        study = FakeStudy()
        expected = list(records(study))
        with TemporaryDirectory() as directory:
            player = Playback(study, directory)
            reader = PlaytestReader(Path(directory), player.trace.session_id)
            initial = reader.poll()
            self.assertEqual(len(initial), 1)
            self.assertIn("paused tick=0", initial[0])
            player.show(96, 4, 2, "east", "pm")
            checkpoint = reader.poll()[0]
            self.assertIn("day_second=86400", checkpoint)
            self.assertIn("day_baseline_minutes=12.5", checkpoint)
            player.checked(
                {
                    "matched": 97,
                    "total": 97,
                    "passed": True,
                    "secret": "must not forward",
                }
            )
            checked = reader.poll()
            self.assertEqual(len(checked), 1)
            self.assertIn(" complete ", checked[0])
            self.assertIn("day_passed=1", checked[0])
            self.assertEqual(
                expected,
                [json_bytes(r) for r in exported(player.trace.path)],
            )
            self.assertEqual(
                json.loads(expected[-1])["state"]["summary"], study.summary()
            )
            player.close()
            self.assertEqual(expected, list(records(study)))

    def test_bounded_large_aggregate_checkpoints(self):
        study = FakeStudy()
        metrics = study.cases["west", 1].groups["day"]
        metrics.travel = 12_345_678_901
        metrics.before = 11_234_567_890
        metrics.after = 1_000_000_000_001
        # Ordinary fields retain the original bound, including minute means.
        metrics.mean = 1_000_000_001
        with TemporaryDirectory() as directory:
            p = Playback(study, directory)
            reader = PlaytestReader(Path(directory), p.trace.session_id)
            reader.poll()
            p.show(96, 1, 1, "west", "day")
            message = reader.poll()[0]
            self.assertIn("day_travel_seconds=12345678901", message)
            self.assertIn("day_upstream_seconds=11234567890", message)
            self.assertNotIn("day_downstream_seconds=", message)
            self.assertNotIn("day_mean_minutes=", message)
            metrics.travel = 2_000_000_000.5
            metrics.before = -1
            p.show(96, 1, 1, "west", "day")
            message = reader.poll()[0]
            self.assertNotIn("day_travel_seconds=", message)
            self.assertNotIn("day_upstream_seconds=", message)
            p.close()

    def test_invalid_selection_atomic(self):
        with TemporaryDirectory() as directory:
            player = Playback(FakeStudy(), directory)
            with self.assertRaises(ValueError):
                player.show(96, True, 2, "east", "pm")
            with self.assertRaises(ValueError):
                player.show(96, 3, 2, "west", "am")
            self.assertEqual(player.tick, 0)
            player.close()

    def test_safe_click_snapshot(self):
        with TemporaryDirectory() as directory:
            p = Playback(FakeStudy(), directory)
            _, state = _snapshot(SimpleNamespace(p=p), "day", p.trace.run_id)
            self.assertEqual(state["west"], 1)
            self.assertEqual(state["period"], 0)
            self.assertEqual(_label("4 W / 2 E"), LABELS["4 W / 2 E"])
            self.assertIsNone(_label("private arbitrary label"))
            p.close()


if __name__ == "__main__":
    unittest.main()
