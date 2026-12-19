"""Read live map traces without Tk or persistent trace files."""

import io
import json
import unittest
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch
from uuid import UUID

from motion import PROFILES, STEPS
from run_trace import SCHEMA, RunTrace
from test_bridge import HeadlessBridge, advance, run_to
from traffic import RUN_LENGTH, SECOND_NS
from turn import vehicle_id


def trace(window: HeadlessBridge) -> RunTrace:
    assert window.trace is not None
    return window.trace


def trace_path(window: HeadlessBridge) -> Path:
    path = trace(window).path
    assert path is not None
    return path


class RunTraceTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.directory = Path(folder.name)

    def window(self, *, demo=False, seed=42, directory=None):
        window = HeadlessBridge.__new__(HeadlessBridge)
        window.seed = seed
        window.trace_dir = directory or self.directory
        window.trace_enabled = True
        HeadlessBridge.__init__(window, demo=demo)
        self.addCleanup(lambda: window.finish_trace("window_close"))
        return window

    def rows(self, window):
        # A separate reader must see complete lines before the writer closes.
        return [
            json.loads(line) for line in trace_path(window).read_text().splitlines()
        ]

    def assert_display(self, record, window):
        displayed = record["displayed"]
        counts = window.crossed + Counter(t.kind for t in window.sample.departures)
        self.assertEqual(displayed["crossed_by_kind"], {k: counts[k] for k in PROFILES})
        self.assertEqual(
            (displayed["queued"], displayed["onmap"], displayed["offmap"]),
            (window.sample.queued, len(window.sample.bodies), window.sample.outside),
        )
        self.assertEqual(
            displayed["peak_queue"], max(window.history + [window.queue_peak])
        )
        self.assertEqual(displayed["paused"], window.clock.paused)

    def start(self, window):
        window.act("surface")
        window.act("ramp")
        if window.demo:
            window.act(" ")

    def test_normal_run_has_live_snapshot_for_every_tick_and_final_totals(self):
        window = self.window()
        self.start(window)
        admitted = set()
        exited = set()
        records = []
        reader = trace_path(window).open(encoding="utf-8")
        self.addCleanup(reader.close)
        for tick in range(1, RUN_LENGTH + 1):
            advance(window)
            fresh = [json.loads(line) for line in reader]
            records.extend(fresh)
            row = next(r for r in fresh if r["event"] == "tick_snapshot")
            self.assertEqual(row["tick"], tick)
            self.assertEqual(row["sample_substep"], STEPS)
            admitted.update(v["id"] for v in row["arrivals"])
            exited.update(v["id"] for v in row["exits"])
            self.assertEqual({v["id"] for v in row["vehicles"]}, admitted - exited)
            end = window.flow.frames[-1]
            self.assertEqual(
                [row["counters"][key] for key in ("onmap", "offmap", "queued")],
                [len(end.bodies), end.outside, end.queued],
            )
            self.assertEqual(
                row["counters"]["crossed_by_kind"],
                {
                    kind: window.crossed[kind]
                    + sum(t.kind == kind for t in end.departures)
                    for kind in PROFILES
                },
            )
            self.assert_display(row, window)
        self.assertEqual(
            [r["tick"] for r in records if r["event"] == "tick_snapshot"],
            list(range(1, RUN_LENGTH + 1)),
        )
        self.assertEqual([r["sequence"] for r in records], list(range(len(records))))
        self.assertTrue(all(r["schema"] == SCHEMA and r["seed"] == 42 for r in records))
        self.assertEqual(
            (records[-1]["event"], records[-1]["reason"]), ("run_end", "complete")
        )
        self.assert_display(records[-1], window)
        self.assertTrue(trace(window).closed)

    def test_partial_sample_actions_and_guided_tick_40_preserve_visible_totals(self):
        window = self.window(demo=True)
        self.start(window)
        run_to(window, 16)
        partial = SECOND_NS * 13 // 24
        advance(window, partial)
        window.act(" ")
        row = self.rows(window)[-1]
        self.assertEqual(row["displayed"]["sample_substep"], STEPS // 2)
        self.assert_display(row, window)
        visible = {
            v["id"]: v for v in row["displayed"]["vehicles"] if v["status"] == "onmap"
        }
        self.assertEqual(set(visible), set(window.sample.bodies))
        self.assertTrue(visible)
        following = window.flow.frames[STEPS // 2 + 1].bodies
        fraction = partial * STEPS / SECOND_NS - STEPS // 2
        for identity, (_, body) in window.sample.bodies.items():
            after = following.get(identity)
            shift = after[1].speed * fraction if after else 0
            self.assertAlmostEqual(
                visible[identity]["rendered_front"], body.front + shift
            )
            self.assertAlmostEqual(
                visible[identity]["rendered_rear"], body.rear + shift
            )
        window.act(" ")
        advance(window, SECOND_NS - partial)
        run_to(window, 40)
        rows = self.rows(window)
        self.assertEqual(
            (rows[-1]["event"], rows[-1]["reason"]), ("auto_pause", "guided_tick_40")
        )
        self.assertEqual(rows[-1]["displayed"]["sample_substep"], STEPS)
        self.assert_display(rows[-1], window)
        window.act("freeway")
        self.assert_display(self.rows(window)[-1], window)
        window.act(" ")
        advance(window, SECOND_NS // 4)
        window.act(" ")
        self.assertEqual(window.city.tick, 40)
        self.assert_display(self.rows(window)[-1], window)
        window.act(" ")
        advance(window, SECOND_NS * 3 // 4)
        run_to(window, RUN_LENGTH)
        self.assert_display(self.rows(window)[-1], window)

    def test_seeded_vehicle_uuid4s_repeat_independently_of_run_identity(self):
        arrivals = []
        for seed in (42, 42, 7):
            window = self.window(seed=seed)
            self.start(window)
            run_to(window, 5)
            trips = [
                v
                for r in self.rows(window)
                if r["event"] == "tick_snapshot"
                for v in r["arrivals"]
            ]
            self.assertTrue(trips)
            for trip in trips:
                self.assertEqual(UUID(trip["id"].split("_", 1)[-1]).version, 4)
                self.assertEqual(trip["id"], vehicle_id(seed, trip["slot"]))
            arrivals.append(trips)
        self.assertEqual(arrivals[0], arrivals[1])
        self.assertNotEqual(arrivals[0], arrivals[2])

    def test_windows_and_restarts_keep_distinct_files_and_session_identity(self):
        first, second = self.window(), self.window()
        self.start(first)
        advance(first)
        old_path = trace_path(first)
        old_id = trace(first).run_id
        session = trace(first).session_id
        for identity in (
            session,
            old_id,
            trace(second).session_id,
            trace(second).run_id,
        ):
            self.assertEqual(UUID(identity.split("_", 1)[-1]).version, 7)
        self.assertLess(session.split("_", 1)[1], old_id.split("_", 1)[1])
        second_bytes = trace_path(second).read_bytes()
        first.act("restart")
        old_bytes = old_path.read_bytes()
        self.assertEqual(json.loads(old_bytes.splitlines()[-1])["reason"], "restart")
        self.assertEqual(trace(first).session_id, session)
        self.assertNotEqual(trace(second).session_id, session)
        self.assertEqual(UUID(trace(first).run_id.split("_", 1)[-1]).version, 7)
        self.assertGreater(
            UUID(trace(first).run_id.split("_", 1)[-1]).int,
            UUID(old_id.split("_", 1)[-1]).int,
        )
        self.assertEqual(len(list(self.directory.glob("*.jsonl"))), 3)
        self.start(first)
        advance(first)
        self.assertEqual(old_path.read_bytes(), old_bytes)
        self.assertEqual(trace_path(second).read_bytes(), second_bytes)

    def test_existing_trace_file_is_never_overwritten(self):
        first = self.window()
        original = trace_path(first).read_bytes()
        with (
            patch(
                "trace_ids.uuid7",
                side_effect=[
                    UUID(trace(first).session_id.split("_", 1)[-1]),
                    UUID(trace(first).run_id.split("_", 1)[-1]),
                ],
            ),
            patch("sys.stderr", new_callable=io.StringIO),
        ):
            collision = self.window()
        self.assertIsNotNone(trace(collision).error)
        self.assertEqual(trace_path(first).read_bytes(), original)
        self.start(collision)
        advance(collision)
        self.assertEqual(collision.city.tick, 1)

    def test_open_and_flush_errors_do_not_stop_simulation(self):
        invalid_directory = self.directory / "file"
        invalid_directory.write_text("occupied")
        with patch("sys.stderr", new_callable=io.StringIO):
            unavailable = self.window(directory=invalid_directory)
            self.start(unavailable)
            run_to(unavailable, RUN_LENGTH)
        self.assertIsNotNone(trace(unavailable).error)
        self.assertEqual(unavailable.city.tick, RUN_LENGTH)

        window = self.window()
        stream = Mock(wraps=trace(window).stream)
        stream.flush.side_effect = OSError("test write failure")
        trace(window).stream = stream
        with patch("sys.stderr", new_callable=io.StringIO):
            self.start(window)
            run_to(window, RUN_LENGTH)
        self.assertEqual(trace(window).error, "OSError")
        self.assertEqual(window.city.tick, RUN_LENGTH)
        self.assertTrue(trace(window).closed)


if __name__ == "__main__":
    unittest.main()
