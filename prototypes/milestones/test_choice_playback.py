"""Navigation, canonical recording and bounded post-click diagnostics."""

import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from choice_playback import Playback
from choice_study import Study
from choice_telemetry import safe_fields
from click_trace import ClickLog, ClickReader
from demo_clicks import _snapshot
from playtest_events import PlaytestReader


class PlaybackTests(unittest.TestCase):
    def test_live_unfinished_and_vehicle_speed_keep_distinct_meanings(self):
        with tempfile.TemporaryDirectory() as directory:
            study = Study()
            player = Playback(study, directory)
            reader = PlaytestReader(Path(directory), player.trace.session_id)
            initial = player.payload()["choice"]
            self.assertEqual(
                initial["unfinished"], player.current["counts"]["unfinished"]
            )
            self.assertGreater(initial["unfinished"], initial["final_unfinished"])
            self.assertEqual(
                initial["final_unfinished"], study.comparison("solo")["unfinished"]
            )
            player.seek(study.middle)
            focus = next(v for v in player.current["vehicles"] if v["slot"] == 0)
            _, state = _snapshot(
                SimpleNamespace(p=player, speed=4), "choice", player.trace.run_id
            )
            self.assertEqual(state["speed"], 4)
            self.assertEqual(state["vehicle_speed"], focus["speed"])
            self.assertEqual(
                state["unfinished"], player.current["counts"]["unfinished"]
            )
            message = " ".join(reader.poll())
            self.assertIn("choice_vehicle_speed=", message)
            self.assertIn("choice_final_unfinished=", message)
            self.assertNotIn("choice_speed=", message)
            self.assertIn("largest_loss", player.payload()["choice"])
            self.assertIn("loss_slot", player.payload()["choice"])
            player.close()

    def test_navigation_and_incremental_canonical_recording(self):
        study = Study()
        with tempfile.TemporaryDirectory() as directory:
            player = Playback(study, directory)
            path = player.trace.turn_path
            self.assertIsNotNone(path)
            assert path is not None
            self.assertEqual(len(path.read_bytes().splitlines()), 1)
            run = player.trace.run_id
            player.toggle()
            for step in (study.start, study.middle, study.finish, study.end):
                player.seek(study.end, guided=True)
                self.assertEqual(player.step, step)
                self.assertFalse(player.running)
            expected = b"".join(study.turns())
            rows = [json.loads(line) for line in expected.splitlines()]
            first, last = rows[0], rows[-1]
            self.assertEqual(first["setup"]["demand"], study.setup()["demand"])
            self.assertEqual(first["setup"]["inputs"], study.setup()["inputs"])
            sample = last["state"]["sample"]
            for mode, trial in study.trials.items():
                self.assertEqual(
                    sample[mode]["counts"]["brake_events"],
                    trial.at(study.end)["counts"]["braking"],
                )
                self.assertEqual(
                    [o["brake_events"] for o in sample[mode]["outcomes"]],
                    [trial.outcomes[s]["braking"] for s in sorted(trial.outcomes)],
                )
            self.assertEqual(path.read_bytes(), expected)
            for mode in ("required", "mixed", "all", "solo"):
                player.select(mode)
                self.assertEqual(player.step, study.end)
                self.assertEqual(player.trace.run_id, run)
                self.assertEqual(player.current, study.at(mode, study.end))
            player.seek(0)
            player.seek(study.end)
            self.assertEqual(path.read_bytes(), expected)
            session = player.trace.session_id
            player.toggle()
            self.assertEqual(player.step, 0)
            self.assertTrue(player.running)
            self.assertNotEqual(player.trace.run_id, run)
            self.assertEqual(player.trace.session_id, session)
            player.close()

    def test_proof_and_after_completion_clicks_remain_observable(self):
        with tempfile.TemporaryDirectory() as directory:
            player = Playback(Study(), directory)
            reader = PlaytestReader(Path(directory), player.trace.session_id)
            reader.poll()
            player.seek(player.end)
            reader.poll()
            player.select("mixed")
            self.assertIn("choice_mode=mixed", " ".join(reader.poll()))
            sequence = player.trace.sequence
            player.checked({"passed": True, "matched": 10, "total": 10})
            self.assertEqual(player.trace.sequence, sequence)
            self.assertIn("choice_passed=1", " ".join(reader.poll()))
            player.close()
            run, state = _snapshot(
                SimpleNamespace(p=player), "choice", player.trace.run_id
            )
            log = ClickLog(Path(directory), player.trace.session_id)
            log.emit(
                run_id=run,
                demo="choice",
                surface="main",
                button=1,
                x=10,
                y=10,
                action="mixed",
                state=state,
            )
            messages = ClickReader(Path(directory), player.trace.session_id).poll()
            self.assertTrue(messages)
            log.emit(
                run_id=run,
                demo="choice",
                surface="main",
                button=1,
                x=10,
                y=10,
                action="mixed",
                state={"others_saved": -7, "mode": "mixed"},
            )
            self.assertIn(
                "others_saved=-7",
                " ".join(ClickReader(Path(directory), player.trace.session_id).poll()),
            )
            rows = [
                json.loads(line)
                for path in Path(directory).glob("*.jsonl")
                for line in path.read_text().splitlines()
            ]
            self.assertTrue(any(row.get("check", {}).get("passed") for row in rows))

    def test_signed_diagnostics_are_bounded_and_vocabulary_is_closed(self):
        self.assertEqual(
            safe_fields(
                {
                    "others_saved": -7,
                    "focus_saved": -2,
                    "net_saved": -9,
                    "x": -1,
                    "queued": -1,
                    "mode": "injected",
                    "secret": 2,
                    "speed": float("nan"),
                    "waiting": 10**1000,
                }
            ),
            {"others_saved": -7, "focus_saved": -2, "net_saved": -9, "x": -1},
        )
        with tempfile.TemporaryDirectory() as directory:
            player = Playback(Study(), directory)
            for operation in (
                lambda: player.select("bad"),
                lambda: player.seek(True),
                lambda: player.seek(1.5),
            ):
                with self.assertRaises(ValueError):
                    operation()
            self.assertEqual(player.step, 0)
            player.close()


if __name__ == "__main__":
    unittest.main()
