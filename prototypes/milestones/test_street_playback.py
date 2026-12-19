"""Playback preserves discrete measured turns across UI navigation."""

import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from playtest_events import PlaytestReader
from sim_identity import json_bytes
from street_playback import Playback
from trace_ids import SCHEMA, new_run_id, new_session_id
from turn_export import TurnStream, records


class Trial:
    def __init__(self, end):
        self.end = end
        self.frames = [
            {"tick": k, "vehicles": [], "counts": {"completed": k}}
            for k in range(end + 1)
        ]
        self.outcomes = {
            0: {
                "slot": 0,
                "status": "completed",
                "travel": end,
                "replan_tick": 1,
                "path": ["s_in", "ba", "s_out"],
            }
        }

    def at(self, tick):
        return self.frames[min(tick, self.end)]


def study():
    value = SimpleNamespace(
        seed=42,
        key="base",
        removed=0,
        affected=0,
        bypass=True,
        probe=0,
        base=Trial(3),
        arm=Trial(3),
        end=5,
        holds=(1, 2),
    )
    value.setup = lambda: {
        "scenario": "street_design",
        "layout": {"key": "base"},
        "demand": [],
    }

    def sample(tick):
        arm = value.arm
        frame = arm.at(tick)
        return (
            {**frame, "outcomes": list(arm.outcomes.values())}
            if tick == arm.end
            else frame
        )

    value.sample = sample
    return value


class PlaybackTests(unittest.TestCase):
    def test_headless_turn_stream_matches_live(self):
        value = study()
        identity = {
            "schema": SCHEMA,
            "seed": value.seed,
            "session_id": new_session_id(),
            "run_id": new_run_id(),
            "demo": True,
        }
        stream = TurnStream()
        stream.consume(dict(identity, event="run_start", tick=0, **value.setup()))
        expected = b"".join(
            json_bytes(
                stream.consume(
                    dict(identity, event="street_frame", tick=k, sample=value.sample(k))
                )
            )
            + b"\n"
            for k in range(value.arm.end + 1)
        )
        with tempfile.TemporaryDirectory() as directory:
            player = Playback(value, directory)
            player.seek(value.end)
            assert player.trace.turn_path is not None
            self.assertEqual(player.trace.turn_path.read_bytes(), expected)
            session = player.session
            player.start(study())
            self.assertEqual(player.session, session)
            self.assertEqual(player.slot, 0)
            self.assertEqual(player.tick, 0)
            with self.assertRaises(ValueError):
                player.follow(True)
            player.finish("window_close")

    def test_navigation_export_and_terminal_clock(self):
        with tempfile.TemporaryDirectory() as directory:
            player = Playback(study(), directory)
            assert player.session is not None
            reader = PlaytestReader(Path(directory), player.session)
            player.toggle()
            player.seek(5, guided=True)
            self.assertEqual(player.tick, 1)
            self.assertFalse(player.running)
            player.seek(0)
            player.seek(5)
            self.assertTrue(player.complete)
            self.assertEqual(player.current["tick"], 3)
            exported = list(records(player.trace.path))
            self.assertEqual([v["tick"] for v in exported], [0, 1, 2, 3])
            self.assertEqual(
                exported[-1]["state"]["sample"]["outcomes"],
                list(player.arm.outcomes.values()),
            )
            self.assertNotIn("street", exported[-1]["state"])
            notice = reader.poll()[0]
            self.assertIn("complete tick=3", notice)
            self.assertIn("base_probe_ticks=3", notice)
            old_run, session = player.trace.run_id, player.session
            player.seek(1)
            self.assertNotEqual(old_run, player.trace.run_id)
            self.assertEqual(session, player.session)
            player.finish("window_close")

    def test_replay_bytes_equal_and_switch_finishes(self):
        with tempfile.TemporaryDirectory() as directory:
            player = Playback(study(), directory)
            player.start(player.study)
            player.seek(5)
            assert player.trace.turn_path is not None
            first = player.trace.turn_path.read_bytes()
            player.toggle()
            player.seek(2)
            player.seek(1)
            player.seek(5)
            assert player.trace.turn_path is not None
            self.assertEqual(first, player.trace.turn_path.read_bytes())

    def test_sanitized_checkpoint(self):
        with tempfile.TemporaryDirectory() as directory:
            player = Playback(study(), directory)
            assert player.session is not None
            reader = PlaytestReader(Path(directory), player.session)
            player.seek(1)
            payload = player.payload()
            payload["street"]["secret"] = "secret\nINJECT"
            payload["street"]["base"]["waiting"] = "secret"
            player.trace.emit("action", 1, control="pause", **payload)
            notice = reader.poll()[0]
            self.assertNotIn("secret", notice)
            player.finish("window_close")
            assert player.trace.path is not None
            rows = [
                json.loads(line) for line in player.trace.path.read_text().splitlines()
            ]
            self.assertEqual(rows[-1]["reason"], "window_close")
