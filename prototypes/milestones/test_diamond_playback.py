"""Navigation remains visible without changing the committed study."""

import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from diamond_playback import Playback
from playtest_events import PlaytestReader
from sim_identity import json_bytes
from trace_ids import SCHEMA, new_run_id, new_session_id
from turn_export import TurnStream


class Study:
    seed, end, fork, peak = 42, 8, 2, 5

    def __init__(self):
        self.base = self.arm = SimpleNamespace(
            at=lambda tick: {
                "tick": tick,
                "counts": dict.fromkeys(
                    (
                        "completed",
                        "unfinished",
                        "unserved",
                        "queued",
                        "offmap",
                        "detours",
                    ),
                    0,
                ),
            },
            outcomes={0: {}, 1: {}, 2: {}},
        )

    def setup(self):
        return {"scenario": "diamond", "inputs": {"fixed": True}}

    def sample(self, tick):
        return {"base": self.base.at(tick), "arm": self.arm.at(tick)}

    def turns(self):
        stream = TurnStream()
        identity = {
            "schema": SCHEMA,
            "run_id": new_run_id(),
            "session_id": new_session_id(),
            "seed": self.seed,
            "demo": True,
        }
        stream.consume(dict(identity, event="run_start", tick=0, **self.setup()))
        for tick in range(self.end + 1):
            yield (
                json_bytes(
                    stream.consume(
                        dict(
                            identity,
                            event="diamond_frame",
                            tick=tick,
                            sample=self.sample(tick),
                        )
                    )
                )
                + b"\n"
            )


class PlaybackTests(unittest.TestCase):
    def test_preview_click_counts_follow_the_display_and_cancel_restores_live(self):
        from demo_clicks import _snapshot
        from diamond_study import Study as DiamondStudy

        with tempfile.TemporaryDirectory() as directory:
            study = DiamondStudy()
            player = Playback(study, directory)
            app = SimpleNamespace(p=player)
            for preview, expected in (
                (True, study.arm.at(study.end)),
                (False, study.base.at(0)),
            ):
                player.preview(preview)
                _, state = _snapshot(app, "diamond", player.trace.run_id)
                self.assertEqual(state["tick"], 0)
                self.assertEqual(state["preview"], int(preview))
                for key in ("queued", "unserved", "detours"):
                    self.assertEqual(state[key], expected["counts"][key])
                    self.assertEqual(state[key], player.payload()["diamond"][key])
            player.close()

    def test_real_preview_focus_and_running_follow(self):
        from diamond_study import Study as DiamondStudy

        with tempfile.TemporaryDirectory() as directory:
            study = DiamondStudy()
            player = Playback(study, directory)
            reader = PlaytestReader(Path(directory), player.trace.session_id)
            player.seek(study.end)
            reader.poll()
            player.preview(True)
            payload = player.payload()["diamond"]
            self.assertEqual(payload["counts_edited"], 1)
            self.assertEqual(
                payload["unserved"], study.arm.at(study.end)["counts"]["unserved"]
            )
            self.assertEqual(payload["route"], "detour")
            self.assertEqual(
                payload["stock_final_travel"], study.base.outcomes[0]["travel"]
            )
            self.assertEqual(
                payload["edit_final_travel"], study.arm.outcomes[0]["travel"]
            )
            self.assertIn("diamond_route=detour", " ".join(reader.poll()))
            player.follow(1)
            self.assertIn("diamond_route=no_route", " ".join(reader.poll()))
            player.preview(False)
            self.assertEqual(player.payload()["diamond"]["counts_edited"], 0)
            player.toggle()
            reader.poll()
            player.follow(2)
            self.assertTrue(player.running)
            self.assertEqual(reader.poll(), [])
            player.close()

    def test_frozen_navigation_and_late_checkpoints(self):
        with tempfile.TemporaryDirectory() as directory:
            study = Study()
            player = Playback(study, directory)
            reader = PlaytestReader(Path(directory), player.trace.session_id)
            path = player.trace.turn_path
            assert path is not None
            expected = b"".join(study.turns())
            self.assertEqual(path.read_bytes(), expected)
            reader.poll()
            player.toggle()
            for tick in (2, 5, 8):
                player.seek(8, guided=True)
                self.assertEqual(player.tick, tick)
                self.assertFalse(player.running)
            reader.poll()
            player.preview(True)
            self.assertIn("diamond_preview=1", " ".join(reader.poll()))
            player.preview(False)
            self.assertIn("diamond_preview=0", " ".join(reader.poll()))
            player.follow(2)
            self.assertIn("diamond_slot=2", " ".join(reader.poll()))
            player.seek(0)
            self.assertEqual(path.read_bytes(), expected)
            player.select(True)
            self.assertEqual(player.slot, 2)
            self.assertEqual(player.tick, 0)
            self.assertTrue(player.applied)
            player.seek(8)
            player.toggle()
            self.assertTrue(player.running)
            self.assertEqual(player.tick, 0)
            player.checked({"passed": True, "matched": 9, "total": 9})
            rows = [
                json.loads(p.read_text().splitlines()[-1])
                for p in Path(directory).glob("*.jsonl")
            ]
            self.assertTrue(any(row.get("check", {}).get("passed") for row in rows))
            player.close()

    def test_invalid_selection_does_not_replace_run(self):
        with tempfile.TemporaryDirectory() as directory:
            player = Playback(Study(), directory)
            run = player.trace.run_id
            for operation in (
                lambda: player.select(1),  # pyright: ignore[reportArgumentType] -- invalid input test
                lambda: player.follow(-1),
                lambda: player.preview(1),  # pyright: ignore[reportArgumentType] -- invalid input test
                lambda: player.seek(1.5),
            ):
                with self.assertRaises(ValueError):
                    operation()
            self.assertEqual(player.trace.run_id, run)
            player.close()


if __name__ == "__main__":
    unittest.main()
