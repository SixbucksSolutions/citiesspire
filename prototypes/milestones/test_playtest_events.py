"""Offline coverage of incremental, sanitized map checkpoint summaries."""

import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from uuid import uuid4, uuid7

from playtest_events import MAX_LINE, POLL_BYTES, PlaytestReader
from trace_ids import LEGACY_SCHEMA as SCHEMA


class PlaytestEventsTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.directory = Path(folder.name)
        self.session, self.run_id = str(uuid4()), str(uuid4())
        self.path = self.directory / f"{self.session}-{self.run_id}.jsonl"
        self.reader = PlaytestReader(self.directory, self.session)

    def row(
        self, sequence=0, tick: object = 1, event: object = "tick_snapshot", **extra
    ) -> dict[str, object]:
        return dict(
            schema=SCHEMA,
            session_id=self.session,
            run_id=self.run_id,
            sequence=sequence,
            tick=tick,
            event=event,
            displayed={
                "queued": 4,
                "onmap": 8,
                "crossed_by_kind": {"car": 2},
                "road_stats": {"roads": {"bridge": {"stopped": 3, "onmap": 8}}},
            },
            **extra,
        )

    def append(self, *rows, path=None):
        with (path or self.path).open("ab") as stream:
            for row in rows:
                stream.write(json.dumps(row).encode() + b"\n")

    def test_v7_and_mixed_restart_versions(self):
        for session_factory in (uuid4, uuid7):
            with self.subTest(session_version=session_factory().version):
                self.session = str(session_factory())
                self.reader = PlaytestReader(self.directory, self.session)
                for factory in (uuid4, uuid7):
                    self.run_id = str(factory())
                    self.path = self.directory / f"{self.session}-{self.run_id}.jsonl"
                    self.append(self.row())
                    messages = self.reader.poll()
                    self.assertEqual(len(messages), 1)
                    self.assertIn(f"run={self.run_id}", messages[0])
                self.assertEqual(
                    len(PlaytestReader(self.directory, self.session).poll()), 2
                )

    def test_first_tick_only_and_displayed_not_counters(self):
        self.append(
            self.row(tick=0, event="run_start"), self.row(1, counters={"queued": 999})
        )
        result = self.reader.poll()
        self.assertEqual(len(result), 1)
        self.assertIn(" started tick=1", result[0])
        # A random recording UUID can itself contain the counter's digits.
        queue_fields = [
            part for part in result[0].split() if part.startswith("queued=")
        ]
        self.assertEqual(queue_fields, ["queued=4"])
        self.assertIn("bridge_stopped/onmap=3/8", result[0])
        self.append(self.row(2, 2))
        self.assertEqual(self.reader.poll(), [])

    def test_latest_checkpoint_and_complete_deduplication(self):
        self.append(
            self.row(),
            self.row(1, 40, "auto_pause", reason="guided_tick_40", demo=True),
        )
        self.assertIn(" paused tick=40", self.reader.poll()[0])
        self.append(self.row(2, 60, "auto_pause", reason="complete"))
        self.assertEqual(self.reader.poll(), [])
        self.append(self.row(3, 60, "run_end", reason="complete"))
        self.assertIn(" complete tick=60", self.reader.poll()[0])
        self.append(self.row(4, 60, "run_end", reason="complete"))
        self.assertEqual(self.reader.poll(), [])

    def test_partial_lf_only_and_skip_history_continues(self):
        self.append(self.row())
        row = json.dumps(self.row(1, 2, "action", control="pause")).encode()
        with self.path.open("ab") as stream:
            stream.write(row)
        self.reader.skip_history()
        self.assertEqual(self.reader.poll(), [])
        with self.path.open("ab") as stream:
            stream.write(b"\n")
        self.assertIn(" paused tick=2", self.reader.poll()[0])
        self.reader.skip_history()  # A second call never discards future records.
        self.append(self.row(2, 3, "run_end", reason="restart"))
        self.assertIn(" restarted tick=3", self.reader.poll()[0])

    def test_new_restart_file_and_other_window_isolation(self):
        self.append(self.row())
        self.reader.poll()
        new_run = str(uuid4())
        path = self.directory / f"{self.session}-{new_run}.jsonl"
        row = self.row()
        row["run_id"] = new_run
        self.append(row, path=path)
        other = self.directory / f"{uuid4()}-{self.run_id}.jsonl"
        self.append(self.row(), path=other)
        result = self.reader.poll()
        self.assertEqual(len(result), 1)
        self.assertIn(new_run, result[0])
        self.assertEqual(len(PlaytestReader(self.directory, self.session).poll()), 2)

    def test_invalid_data_and_duplicate_sequence_recover(self):
        wrongs = [
            {"schema": "wrong"},
            {"session_id": str(uuid4())},
            {"run_id": str(uuid4())},
            {"sequence": True},
            {"tick": -1},
        ]
        for fields in wrongs:
            row = self.row()
            row.update(fields)
            self.append(row)
        with self.path.open("ab") as stream:
            stream.write(b"not json\n\xff\n[]\n" + b"x" * (MAX_LINE + 5))
        self.assertEqual(self.reader.poll(), [])
        with self.path.open("ab") as stream:
            stream.write(b"\n")
        self.append(self.row(), self.row(event="action", control="pause"))
        self.assertIn(" started ", self.reader.poll()[0])
        self.append(self.row(1, 3, "action", control="pause"))
        self.assertIn(" paused ", self.reader.poll()[0])

    def test_poll_io_budget_and_oversized_line_recovery(self):
        with self.path.open("wb") as stream:
            stream.write(b"x" * (POLL_BYTES + 100) + b"\n")
        self.append(self.row())
        self.assertEqual(self.reader.poll(), [])
        self.assertEqual(self.reader._runs[self.run_id].offset, POLL_BYTES)
        self.assertIn(" started ", self.reader.poll()[0])

    def test_missing_directory_and_malformed_container_are_harmless(self):
        reader = PlaytestReader(self.directory / "absent", self.session)
        self.assertEqual(reader.poll(), [])
        self.append(self.row(event="run_end", reason="complete"))
        # All optional records may have unexpected JSON shapes.
        row = self.row(1, 3, "action", control="pause")
        row["displayed"] = ["SECRET"]
        self.path.unlink()
        self.append(row)
        self.assertIn(" paused tick=3", self.reader.poll()[0])

    def test_trace_prose_and_malformed_stats_never_escape(self):
        row = self.row(
            event="run_end",
            reason="complete",
            comparison={
                "matched": True,
                "complete": True,
                "baseline": {"wait": 120, "completed": 20},
                "current": {"wait": 80, "completed": 30},
                "baseline_label": "SECRET",
                "run_label": "SECRET",
            },
        )
        row["displayed"] = {
            "queued": "SECRET",
            "offmap": float("inf"),
            "peak_queue": True,
            "onmap": 8,
            "crossed_by_kind": {"car": 2},
            "road_stats": {
                "roads": {
                    "bridge": {"stopped": 3, "onmap": 8},
                    "SECRET": {"onmap": 5, "stopped": 2},
                }
            },
        }
        self.append(row)
        result = self.reader.poll()[0]
        self.assertNotIn("SECRET", result)
        self.assertNotIn("inf", result)
        self.assertNotIn("peak_queue", result)
        self.assertIn("baseline_wait=120 current_wait=80", result)
        self.assertIn("baseline_completed=20 current_completed=30", result)
        self.assertLess(len(result), 1000)

    def test_finished_mismatched_comparison_and_no_reopen(self):
        self.append(
            self.row(
                event="run_end",
                reason="complete",
                comparison={
                    "complete": True,
                    "matched": False,
                    "baseline": {"wait": 123},
                    "current": {"wait": 20},
                },
            )
        )
        result = self.reader.poll()[0]
        self.assertIn("comparison=mismatched", result)
        self.assertNotIn("baseline_wait", result)
        with patch.object(
            Path, "open", side_effect=AssertionError("ended file reopened")
        ):
            self.assertEqual(self.reader.poll(), [])

    def test_only_supported_significant_events(self):
        for seq, extra in enumerate(
            [
                {"event": "run_start", "tick": 0},
                {"event": "action", "control": "build_surface"},
                {"event": "auto_pause", "reason": "guided_tick_40", "demo": False},
                {"event": "action", "control": "resume"},
            ]
        ):
            self.append(self.row(seq, **extra))
        self.assertEqual(self.reader.poll(), [])
        self.append(self.row(5, 3, "run_end", reason="window_close"))
        self.assertIn(" closed ", self.reader.poll()[0])

    def test_empty_exit_and_invalid_constructor(self):
        row = self.row(tick=0, event="run_end", reason="window_close")
        row["displayed"] = {}
        self.append(row)
        self.assertEqual(self.reader.poll(), [])
        for value in ("invalid", str(uuid4()).upper(), None):
            with self.assertRaises(ValueError):
                # Deliberately exercise invalid constructor inputs.
                PlaytestReader(self.directory, value)  # pyright: ignore[reportArgumentType]


if __name__ == "__main__":
    unittest.main()
