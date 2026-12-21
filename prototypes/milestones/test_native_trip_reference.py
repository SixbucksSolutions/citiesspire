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
from day_demand import Request
from native_day_reference import _length, _Side
from native_demand_reference import _encode
from native_trip_demo import explanation
from native_trip_playback import Playback
from native_trip_reference import _records, _Trip
from native_trip_study import Trip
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
        self.request = Request(0, 0, False)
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
        for i in range(26):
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
