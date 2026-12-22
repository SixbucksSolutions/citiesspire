"""Small, in-memory corruption tests for the headless trip audit."""

import hashlib
import json
import tempfile
import unittest
from copy import deepcopy
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from coverage_network import Corridor
from day_demand import DemandSample
from native_day_reference import _length, _Side
from native_demand_reference import _encode
from native_trip_demo import NativeTripWindow, explanation
from native_trip_playback import Playback
from native_trip_reference import _records, _Trip, timing_report
from native_trip_study import Trip
from native_trip_timing import TripTiming
from playtest_events import PlaytestReader
from sim_identity import json_bytes


def _row(tick, event, reason, before=None, after=None, limit=None) -> dict:
    return {
        "tick": tick,
        "slot": 0,
        "event": event,
        "before": before,
        "after": after,
        "limit_mm": limit,
        "leader_slot": None,
        "following": False,
        "reason": reason,
    }


class TripReferenceTests(unittest.TestCase):
    def setUp(self):
        # Keep the real FIFO replay. Scale two links down to a few movements
        # and take a through route at cruise with one off-map step.
        graph = Mock(spec=Corridor)
        keys = ["west.approach", "west.deck.D1"]
        graph.links = {k: Mock(id=k) for k in keys}
        graph.paths = [keys, keys]
        links = [{"key": k, "id": k, "length_mm": _length(k)} for k in keys]
        self.net: dict = {"links": links, "paths": [[0, 1], [0, 1]], "lanes": [1, 1]}
        self.road = _Side("west", graph, self.net)
        self.road.request(0)
        self.request = DemandSample(0, 0, False)
        self.birth = dict(json.loads(_encode(42, "west", self.request)), route=1)
        speed = 1429
        first = links[0]["length_mm"] = 4500 + 2 * speed
        second = links[1]["length_mm"] = 23 * speed - 4500
        start = [0, 0, 4500, speed]
        entered = [0, 0, 4500 + speed, speed]
        deck = [1, 1, 0, speed]
        self.rows = [
            _row(0, "wait", "offmap"),
            _row(1, "admit", "receiver", start, entered, first + second),
            _row(2, "transfer", "receiver", entered, deck, first + second),
        ]
        for i in range(1, 23):
            next_pose = [1, 1, i * speed, speed]
            reason, limit = (
                ("terminal", second + 4499) if i <= 4 else ("reserved", None)
            )
            self.rows.append(_row(i + 2, "move", reason, deck, next_pose, limit))
            deck = next_pose
        self.rows.append(_row(25, "exit", "exit", deck))

    def test_replay_resumes_without_a_spurious_pause(self):
        trip = SimpleNamespace(
            birth=self.birth,
            side="west",
            holds={"Request": 0, "Admitted": 1, "Arrived": 25},
            frames=self.rows,
            stats={"brake_steps": 0, "stopped_steps": 0},
        )
        study = SimpleNamespace(
            trips=[trip],
            end=25,
            select=lambda i: (trip, i),
            holds=trip.holds,
            report={"steps": 26},
        )
        with tempfile.TemporaryDirectory() as tmp:
            play = Playback(study, Path(tmp))
            try:
                reader = PlaytestReader(Path(tmp), play.trace.session_id)
                self.assertIn("paused tick=0", " ".join(reader.poll()))
                play.seek(25)
                reader.poll()
                play.play()
                self.assertTrue(play.running)
                self.assertNotIn("paused tick=0", " ".join(reader.poll()))
                play.advance()
                self.assertIn("paused tick=1", " ".join(reader.poll()))
            finally:
                play.close()

    def test_viewer_rejects_stale_creation_fields(self):
        for entity in ("driver", "vehicle"):
            for field, bad in (
                ("created_tick", 1),
                ("created_substep", False),
                ("type", "other"),
            ):
                with self.subTest(entity=entity, field=field):
                    birth = deepcopy(self.birth)
                    birth[entity][field] = bad
                    with self.assertRaisesRegex(ValueError, "creation record"):
                        Trip(Path("."), "west", {"birth": birth, "slot": 0}, self.net)

    def test_explanation_distinguishes_following_and_junction_clearance(self):
        f = _row(1, "move", "crossing", [0, 0, 4500, 0], [0, 0, 4518, 18], 6000)
        self.assertIn("junction", explanation(f))
        self.assertNotIn("rear still", explanation(f))
        f["following"] = True
        f["after"][3] = 0
        self.assertIn("restarting", explanation(f))
        f["before"][3] = 150
        f["after"][3] = 112
        f["limit_mm"] = 5200
        self.assertIn("0.8 m", explanation(f))
        f["before"][3] = 1429
        f["after"][3] = 1426
        f["limit_mm"] = 4500 + 27478
        self.assertIn("27.588 m", explanation(f))

    def _trip(self, extra=b""):
        raw = b"".join(json_bytes(r) + b"\n" for r in self.rows)
        receipt = {
            "slot": 0,
            "birth": self.birth,
            "matched": len(self.rows),
            "bytes": len(raw),
            "sha256": hashlib.sha256(raw).hexdigest(),
        }
        with patch("native_trip_reference.demand", return_value=[self.request]):
            return _Trip(self.road, self.net, receipt, BytesIO(raw + extra))

    def _read(self, trip):
        events = {1: [[0, 0]], 2: [[1, 0, 1]], 25: [[2, 0]]}
        for i in range(len(self.rows)):
            active = int(0 < i < 25)
            trip.advance(
                i,
                events.get(i, []),
                [1, active, int(i == 0), int(i == 0), int(i == 25), 0],
            )
        return trip.result()

    def test_trip_duration_includes_wait_and_rear_clearance(self):
        stats = self._read(self._trip())
        self.assertEqual(stats["offmap_steps"], 1)
        self.assertEqual(stats["travel_steps"], 26)
        self.assertEqual(stats["transfers"], 1)
        self.assertEqual(stats["driver"], self.birth["driver"]["id"])

    def test_missing_exit_is_corrupt_even_with_matching_digest(self):
        self.rows.pop()
        trip = self._trip()
        with self.assertRaisesRegex(ValueError, "Missing exit"):
            self._read(trip)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            trip.stream.seek(0)
            (root / "west.jsonl").write_bytes(trip.stream.read())
            with self.assertRaisesRegex(ValueError, "Trip incomplete"):
                Trip(root, "west", trip.receipt, self.net)

    def test_changed_identity(self):
        self.birth["vehicle"]["created_tick"] = 1
        with self.assertRaisesRegex(ValueError, "birth"):
            self._trip()

    def test_rehashed_wrong_event(self):
        self.rows[2]["event"] = "move"
        with self.assertRaisesRegex(ValueError, "event differs"):
            self._read(self._trip())

    def test_rehashed_wrong_seam_distance(self):
        self.rows[2]["after"][2] += 1
        with self.assertRaisesRegex(ValueError, "Distance"):
            self._read(self._trip())

    def test_rehashed_wrong_limit(self):
        self.rows[1].update(
            reason="seam", limit_mm=self.net["links"][0]["length_mm"] - 1
        )
        with self.assertRaisesRegex(ValueError, "braking room"):
            self._read(self._trip())

    def test_rehashed_excessive_braking(self):
        self.rows[1]["after"][2] -= 39
        self.rows[1]["after"][3] -= 39
        with self.assertRaisesRegex(ValueError, "braking or acceleration"):
            self._read(self._trip())

    def test_rehashed_reservation_beyond_braking_range(self):
        self.rows[3].update(reason="reserved", limit_mm=None)
        with self.assertRaisesRegex(ValueError, "reserved exit"):
            self._read(self._trip())

    def test_leader_must_occupy_the_expected_queue(self):
        trip = self._trip()
        self.road.leg[1] = 0
        self.road.leg[2] = 0
        row = dict(
            self.rows[1], reason="leader", following=True, leader_slot=2, limit_mm=7000
        )
        with self.assertRaisesRegex(ValueError, "same-lane leader"):
            trip._constraint(row, 1, 0, 7358)

    def test_extra_trip_row(self):
        with self.assertRaisesRegex(ValueError, "extra trip"):
            self._read(self._trip(b"{}\n"))

    def test_changed_receipt(self):
        trip = self._trip()
        trip.receipt["sha256"] = "0" * 64
        with self.assertRaisesRegex(ValueError, "sha256"):
            self._read(trip)

    def test_first_day_difference_including_truncation(self):
        for other in (b"a\nB\nc\n", b"a\n", b"a\nb\r\nc\n"):
            with (
                self.subTest(other=other),
                self.assertRaisesRegex(ValueError, "tick 1"),
            ):
                list(_records(BytesIO(b"a\nb\nc\n"), BytesIO(other), 3))
        with self.assertRaisesRegex(ValueError, "tick 3"):
            list(_records(BytesIO(b"a\nb\nc\nd\n"), BytesIO(b"a\nb\nc\n"), 3))


class TripTimingTests(unittest.TestCase):
    def assert_presentations(self, timing, outcome, rows):
        report = timing_report(timing)
        canvas = Mock(spec=NativeTripWindow)
        NativeTripWindow.timing(canvas, timing)
        labels = [call.args[2] for call in canvas.text.call_args_list]
        self.assertIn(outcome, report)
        self.assertIn(outcome, labels)
        self.assertIn("12 steps/s", report)
        self.assertTrue(any("12 steps/s" in text for text in labels))
        for label, value in rows.items():
            self.assertIn(f"{label}  {value}", report)
            self.assertEqual(labels[labels.index(label) + 1], value)

    def test_header_clock_and_step_share_the_same_boundary(self):
        window = Mock(spec=NativeTripWindow, p=SimpleNamespace())
        for event, tick, expected in (
            ("wait", 345564, "07:59:57.00\nStep 345,564"),
            ("admit", 345572, "07:59:57.67\nStep 345,572"),
            ("move", 380752, "08:48:49.33\nStep 380,752"),
            ("exit", 380753, "08:48:49.50\nStep 380,754"),
            ("exit", 1036799, "D+1 00:00:00.00\nStep 1,036,800"),
        ):
            with self.subTest(event=event, tick=tick):
                window.p.current = {"event": event, "tick": tick}
                self.assertEqual(NativeTripWindow.position_label(window), expected)
                self.assertEqual(window.p.current["tick"], tick)

    def test_car_40067(self):
        stats = {
            "request_tick": 345564,
            "admit_tick": 345572,
            "exit_tick": 380753,
            "offmap_steps": 8,
            "travel_steps": 35190,
            "stopped_steps": 15505,
        }
        before = json_bytes(stats)
        self.assert_presentations(
            TripTiming.completed(stats),
            "Whole trip · Arrived",
            {
                "Desired departure time": "07:59:57.00 · 345,564",
                "Actual departure time (entry)": "07:59:57.67 · 345,572",
                "Arrival time": "08:48:49.50 · 380,754",
                "Departure delay (before entry)": "8 steps · 0m 00.67s",
                "Time in the network": "35,182 steps · 48m 51.83s",
                "Elapsed time from desired departure": "35,190 steps · 48m 52.50s",
                "Stopped time on the road (within network)": "15,505 steps · 21m 32.08s",
            },
        )
        self.assertEqual(before, json_bytes(stats))

    def test_immediate_entry_and_midnight_clearance(self):
        timing = TripTiming.completed(
            {
                "request_tick": 1036788,
                "admit_tick": 1036788,
                "exit_tick": 1036799,
                "offmap_steps": 0,
                "travel_steps": 12,
                "stopped_steps": 0,
            }
        )
        self.assert_presentations(
            timing,
            "Whole trip · Arrived",
            {
                "Actual departure time (entry)": "23:59:59.00 · 1,036,788",
                "Arrival time": "D+1 00:00:00.00 · 1,036,800",
                "Departure delay (before entry)": "0 steps · 0m 00.00s",
                "Time in the network": "12 steps · 0m 01.00s",
                "Elapsed time from desired departure": "12 steps · 0m 01.00s",
            },
        )

    def test_still_waiting_at_cutoff(self):
        self.assert_presentations(
            TripTiming.waiting(12, 20),
            "Unserved at cutoff · Wait so far 8 steps · 0m 00.67s",
            {
                "Desired departure time": "00:00:01.00 · 12",
                "Actual departure time (entry)": "Unset",
                "Arrival time": "Unset",
                "Departure delay (before entry)": "Unset",
                "Time in the network": "Unset",
                "Elapsed time from desired departure": "Unset",
                "Stopped time on the road (within network)": "Unset",
            },
        )
