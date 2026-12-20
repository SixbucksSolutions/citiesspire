"""Static report diagnostics without GUI or simulation."""

import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

from click_labels import DEMO_NAMES, LABELS
from click_trace import ClickLog, ClickReader
from demo_clicks import _snapshot
from playtest_events import PlaytestReader
from shore_playback import Playback
from shore_telemetry import safe_fields


class PlaybackTests(unittest.TestCase):
    def test_navigation_and_close_without_turns(self):
        with TemporaryDirectory() as directory:
            p = Playback(directory=directory)
            reader = PlaytestReader(Path(directory), p.trace.session_id)
            self.assertEqual(reader.poll(), [])
            for direction in ("east", "west"):
                for selection in ("deck", "sf", "oakland", "crossing"):
                    p.show(direction, selection, {"lanes": 5, "connected": True})
                    message = " ".join(reader.poll())
                    self.assertIn(
                        "complete" if selection == "crossing" else "paused", message
                    )
                    self.assertIn(f"shore_direction={direction}", message)
                    self.assertIn(f"shore_selection={selection}", message)
            p.close()
            self.assertIn("closed", " ".join(reader.poll()))
            p.close()
            self.assertIsNone(p.trace.turn_path)
            assert p.trace.path is not None
            rows = [json.loads(line) for line in p.trace.path.read_text().splitlines()]
            self.assertEqual(rows[0]["scenario"], "shore_inventory")
            self.assertEqual(rows[-1]["reason"], "window_close")

    def test_closed_fields_and_invalid_navigation(self):
        self.assertEqual(
            safe_fields(
                {
                    "lanes": 1,
                    "estimated": 5,
                    "connected": False,
                    "crossing_route": True,
                    "unknown": "private",
                }
            ),
            {"lanes": 1, "estimated": 5, "connected": False, "crossing_route": True},
        )
        for field, values in {
            "lanes": (0, 6, True, "5"),
            "estimated": (-1, 6, True),
            "connected": (1, "yes"),
            "crossing_route": (0, "no"),
        }.items():
            for value in values:
                self.assertEqual(safe_fields({field: value}), {})
        with TemporaryDirectory() as directory:
            p = Playback(directory=directory)
            for direction, selection in (("north", "deck"), ("east", "private")):
                with self.assertRaises(ValueError):
                    p.show(direction, selection, {})
            p.show("west", "sf", {"direction": "east", "selection": "deck"})
            self.assertEqual(p.payload()["shore"]["direction"], "west")
            self.assertEqual(p.payload()["shore"]["selection"], "sf")
            p.close()

    def test_clicks_use_exact_labels_and_filtered_snapshot(self):
        self.assertEqual(DEMO_NAMES["ShoreWindow"], "shore")
        with TemporaryDirectory() as directory:
            p = Playback(directory=directory)
            p.show(
                "east",
                "crossing",
                {"connected": True, "crossing_route": False, "private": "secret"},
            )
            run, state = _snapshot(SimpleNamespace(p=p), "shore", p.trace.run_id)
            self.assertNotIn("private", state)
            log = ClickLog(Path(directory), p.trace.session_id)
            for label in (
                "Eastbound",
                "Westbound",
                "SF ramp",
                "Oakland ramp",
                "Deck lanes",
                "Check crossing",
            ):
                log.emit(
                    run_id=run,
                    demo="shore",
                    surface="main",
                    button=1,
                    x=10,
                    y=10,
                    action=LABELS[label],
                    state=state,
                )
            messages = " ".join(ClickReader(Path(directory), p.trace.session_id).poll())
            self.assertIn("crossing_route=False", messages)
            self.assertEqual(len(log.path.read_text().splitlines()), 6)
            p.close()


if __name__ == "__main__":
    unittest.main()
