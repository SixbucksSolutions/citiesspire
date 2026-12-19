"""Offline coverage of opt-in click logging and incremental safe summaries."""

import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from click_trace import MAX_LINE, POLL_BYTES, ClickLog, ClickReader
from playtest_events import PlaytestReader
from trace_ids import SCHEMA, new_run_id, new_session_id


class ClickTraceTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.directory = Path(folder.name)
        self.session = new_session_id()
        self.run_id = new_run_id()
        self.log = ClickLog(self.directory, self.session)
        self.reader = ClickReader(self.directory, self.session)

    def emit(self, **changes):
        args: dict = {
            "run_id": self.run_id,
            "demo": "street",
            "surface": "map",
            "button": 1,
            "x": 31,
            "y": 42,
            "action": "parcel",
            "state": {"slot": 2, "plan": "wide"},
        }
        args.update(changes)
        self.log.emit(**args)

    def row(self):
        self.emit()
        return json.loads(self.log.path.read_bytes().splitlines()[-1])

    def test_all_clicks_grouped_ordered_across_runs(self):
        for _ in range(19):
            self.emit()
        other = new_run_id()
        self.emit(run_id=other, action="cancel")
        messages = self.reader.poll()
        self.assertEqual(len(messages), 4)
        self.assertEqual(
            [message.count("button=1") for message in messages], [8, 8, 3, 1]
        )
        joined = "; ".join(messages)
        self.assertTrue(
            all(joined.index(f"#{i} ") < joined.index(f"#{i + 1} ") for i in range(19))
        )
        self.assertIn(f"run={other} clicks #19", messages[-1])
        self.assertIn("x=31 y=42 demo=street surface=map action=parcel", joined)
        self.assertIn("state=(plan=wide,slot=2)", joined)
        self.assertEqual(self.reader.poll(), [])

    def test_writer_rejects_arbitrary_fields_and_bad_types(self):
        for changes in (
            {"action": "SECRET"},
            {"surface": "SECRET"},
            {"demo": "SECRET"},
            {"x": True},
            {"x": -1},
            {"y": 8193},
            {"button": True},
            {"button": 4},
            {"state": {"SECRET": 2}},
            {"state": {"tick": True}},
            {"state": {"case": "SECRET"}},
            {"state": {"plan": []}},
            {"state": {"side": "SECRET"}},
            {"run_id": self.session},
        ):
            with self.subTest(changes=changes):
                self.emit(**changes)
        self.assertEqual(self.log.path.read_bytes(), b"")
        self.emit(state={"tick": 1, "side": "north", "complete": 1})
        self.assertEqual(len(self.reader.poll()), 1)

    def test_reader_revalidates_and_rejects_cross_session_duplicate_or_prose(self):
        row = self.row()
        self.reader.poll()
        with self.log.path.open("ab") as stream:
            stream.write(b"not-json\n[]\n\xff\n")
            for extra in (
                {"session_id": new_session_id()},
                {"run_id": self.session},
                {"action": "SECRET"},
                {"state": {"tick": True}},
                {"arbitrary": "SECRET"},
                {"sequence": True},
                {"state": {"plan": []}},
                {"button": 0},
                {"demo": []},
                {"surface": {}},
                {"action": {}},
            ):
                bad = row | {"sequence": 1} | extra
                stream.write(json.dumps(bad).encode() + b"\n")
            stream.write(json.dumps(row).encode() + b"\n")
        self.assertEqual(self.reader.poll(), [])
        self.emit(action="cancel")
        self.assertIn("#1 ", self.reader.poll()[0])

    def test_partial_and_oversize_are_bounded_and_recover(self):
        row = self.row()
        self.reader.poll()
        line = json.dumps(row | {"sequence": 1}).encode()
        with self.log.path.open("ab") as stream:
            stream.write(line[:20])
        self.assertEqual(self.reader.poll(), [])
        self.assertEqual(len(self.reader._pending), 20)
        with self.log.path.open("ab") as stream:
            stream.write(line[20:] + b"\n" + b"x" * (POLL_BYTES + 100))
        result = self.reader.poll()
        self.assertIn("#1 ", result[0])
        self.assertLessEqual(len(self.reader._pending), MAX_LINE)
        with self.log.path.open("ab") as stream:
            stream.write(b"\n" + json.dumps(row | {"sequence": 2}).encode() + b"\n")
        self.assertIn("#2 ", self.reader.poll()[0])

    def test_budget_can_split_valid_line_without_loss(self):
        self.emit()
        with patch("click_trace.POLL_BYTES", 17):
            messages = []
            for _ in range(100):
                messages.extend(self.reader.poll())
        self.assertEqual(len(messages), 1)
        self.assertIn("#0 ", messages[0])

    def test_row_budget_preserves_remaining_clicks_for_later_polls(self):
        for _ in range(180):
            self.emit()
        batches = [self.reader.poll() for _ in range(4)]
        self.assertEqual(
            [sum(message.count("button=1") for message in batch) for batch in batches],
            [64, 64, 52, 0],
        )

    def test_attach_large_partial_is_bounded_and_recovers(self):
        self.log.path.write_bytes(b"x" * (POLL_BYTES * 2))
        self.reader.skip_history()
        self.assertLessEqual(
            self.log.path.stat().st_size - self.reader.offset, MAX_LINE + 1
        )
        with self.log.path.open("ab") as stream:
            stream.write(b"\n")
        self.emit()
        self.assertIn("#0 ", self.reader.poll()[0])

    def test_reader_io_errors_and_invalid_session_are_harmless(self):
        with patch.object(Path, "open", side_effect=OSError("unreadable")):
            self.assertEqual(self.reader.poll(), [])
            self.reader.skip_history()
        reader = ClickReader(self.directory, "../invalid")
        reader.skip_history()
        self.assertEqual(reader.poll(), [])

    def test_attach_skips_complete_prefix_and_keeps_partial(self):
        row = self.row()
        with self.log.path.open("ab") as stream:
            stream.write(json.dumps(row | {"sequence": 1}).encode())
        reader = PlaytestReader(self.directory, self.session)
        reader.skip_history()
        self.assertEqual(reader.poll(), [])
        with self.log.path.open("ab") as stream:
            stream.write(b"\n")
        self.assertIn("#1 ", reader.poll()[0])
        reader.skip_history()
        with self.log.path.open("ab") as stream:
            stream.write(json.dumps(row | {"sequence": 2}).encode() + b"\n")
        self.assertIn("#2 ", reader.poll()[0])

    def test_clicks_continue_after_complete_and_without_run_trace(self):
        self.emit()
        reader = PlaytestReader(self.directory, self.session)
        self.assertIn(" clicks ", reader.poll()[0])
        path = self.directory / f"{self.session}-{self.run_id}.jsonl"
        path.write_text(
            json.dumps(
                {
                    "schema": SCHEMA,
                    "session_id": self.session,
                    "run_id": self.run_id,
                    "sequence": 0,
                    "tick": 60,
                    "event": "run_end",
                    "reason": "complete",
                }
            )
            + "\n"
        )
        self.assertIn(" complete ", reader.poll()[0])
        self.emit(action="replay_check", state={"complete": 1})
        self.assertIn("action=replay_check", reader.poll()[0])

    def test_checkpoint_budget_does_not_starve_clicks(self):
        self.emit()
        reader = PlaytestReader(self.directory, self.session)
        with patch("playtest_events.POLL_BYTES", 0):
            self.assertIn(" clicks ", reader.poll()[0])

    def test_collision_and_io_errors_disable_without_touching_existing_log(self):
        self.emit()
        original = self.log.path.read_bytes()
        other = ClickLog(self.directory, self.session)
        other.emit(
            run_id=self.run_id,
            demo="street",
            surface="main",
            button=1,
            x=0,
            y=0,
            action="cancel",
            state={},
        )
        self.assertEqual(self.log.path.read_bytes(), original)
        with patch("click_trace.os.open", side_effect=OSError("unwritable")):
            self.emit()
        self.emit()
        self.assertEqual(self.log.path.read_bytes(), original)

    def test_replaced_file_is_not_adopted(self):
        self.log.path.rename(self.log.path.with_suffix(".old"))
        self.log.path.write_bytes(b"sentinel\n")
        self.emit()
        self.assertEqual(self.log.path.read_bytes(), b"sentinel\n")

    def test_symlinks_are_refused(self):
        # Mock the OS query so coverage does not depend on Windows developer mode.
        with patch.object(Path, "is_symlink", return_value=True):
            self.emit()
            self.assertEqual(self.reader.poll(), [])
            other = ClickLog(self.directory, new_session_id())
        self.assertEqual(self.log.path.read_bytes(), b"")
        self.assertTrue(other._disabled)


if __name__ == "__main__":
    unittest.main()
