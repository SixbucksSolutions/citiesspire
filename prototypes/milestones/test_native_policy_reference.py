"""Small corruption fixtures for the four-run audit. No full workday needed."""

import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import native_policy_reference as audit
from coverage_network import Corridor
from native_day_reference import _length


def _road(mode="toggle", changes=1):
    # Routes 1 and 6 share the same approach and section here. Keep the
    # actual assignment function, request queues and lifecycle replay.
    keys = ["west.approach", "west.deck.D1.part.1", "west.deck.D2.part.1"]
    graph = Mock(spec=Corridor)
    graph.links = {k: Mock(id=k) for k in keys}
    graph.paths = [keys[:2]] * 7
    net = {
        "links": [{"key": k, "id": k, "length_mm": _length(k)} for k in keys],
        "paths": [[0, 1]] * 7,
        "lanes": [1] * 7,
    }
    policy = {
        "mode": mode,
        "west_slot": 1,
        "trips": [
            [
                [0, 0, 601, 0, 0, 0, 0, True, 1, True],
                [0, 1, 600, 0, 0, 1, changes, False, 6, mode == "toggle"],
            ]
        ],
        "events": [[]],
    }
    with patch.dict(audit.DIRECTION_AADT, west=2):
        return audit._Road("west", graph, net, policy, 0)


def _enter(road):
    road.birth(0, {"slot": 0, "class": "truck", "route": 1})
    road.birth(0, {"slot": 1, "class": "car", "route": 6})
    road.movement(0, [[0, 0]], [2, 1, 1, 1, 0, 0])
    road.movement(1, [[1, 0, 1], [0, 1]], [2, 2, 0, 0, 0, 0])
    road.movement(2, [[1, 1, 1]], [2, 2, 0, 0, 0, 0])


PASS = [
    [12, 1, 1, 2, True],
    [48, 1, 1, 2, False],
    [500, 1, 2, 1, True],
    [536, 1, 2, 1, False],
]


class PolicyReferenceTests(unittest.TestCase):
    def test_only_selected_odd_west_slot_gets_permission(self):
        def enabled(mode):
            return {
                (side, slot)
                for side in audit.DIRECTIONS
                for slot in range(6)
                if audit._permission(mode, side, slot, 3)
            }

        self.assertEqual(enabled("mandatory"), set())
        self.assertEqual(len(enabled("all")), 12)
        self.assertEqual(len(enabled("mixed")), 6)
        self.assertEqual(enabled("toggle"), enabled("mixed") | {("west", 3)})
        road = _road()
        road.rows[0][9] = False
        with self.assertRaisesRegex(ValueError, "permission"):
            _enter(road)

    def test_same_birth_includes_ids_routes_and_creation_records(self):
        birth = {
            "driver": {"id": "a", "created_tick": 0},
            "vehicle": {"id": "b"},
            "route": 6,
        }
        reference = []
        audit._inputs("mandatory", 0, [birth], reference)
        audit._inputs("all", 0, [birth], reference)
        for edit in ({"driver": {"id": "a"}}, {"vehicle": {"id": "c"}}, {"route": 7}):
            with self.subTest(edit=edit), self.assertRaisesRegex(ValueError, "Births"):
                audit._inputs("mixed", 0, [birth | edit], reference)
        with self.assertRaisesRegex(ValueError, "departure window"):
            audit._inputs("toggle", 1, [birth], reference)

    def test_each_pass_swaps_one_pair_and_reconciles_occupancy(self):
        road = _road()
        _enter(road)
        road.events = iter(PASS)
        for tick, *event in PASS:
            road.lane(tick, event)
            if tick in (48, 500):
                road.check_links([[0, 0], [1, 0], [1, 0]])
        road.check_links([[0, 0], [2, 0], [0, 0]])
        for tick in range(3, 600):
            road.movement(tick, [], [2, 2, 0, 0, 0, 0])
        road.movement(600, [[2, 1]], [2, 1, 0, 0, 1, 0])
        road.movement(601, [[2, 0]], [2, 0, 0, 0, 2, 0])
        road.finish()
        road.rows[1][5] += 1
        with self.assertRaisesRegex(ValueError, "ledger"):
            road.finish()

    def test_no_unpermitted_pass_or_missing_crossing(self):
        road = _road("mixed", 0)
        _enter(road)
        road.events = iter(PASS)
        with self.assertRaisesRegex(ValueError, "Illegal pass"):
            road.lane(12, PASS[0][1:])
        road = _road()
        _enter(road)
        road.events = iter(PASS)
        with self.assertRaisesRegex(ValueError, "unmatched"):
            road.lane(12, [1, 1, 2, False])

    def test_reject_wrong_duration_early_exit_and_wrong_order(self):
        road = _road()
        _enter(road)
        road.events = iter([PASS[0], [47, *PASS[1][1:]]])
        road.lane(12, PASS[0][1:])
        with self.assertRaisesRegex(ValueError, "crossing phase"):
            road.lane(47, PASS[1][1:])
        with self.assertRaisesRegex(ValueError, "unfinished pass"):
            road.movement(600, [[2, 1]], [2, 1, 0, 0, 1, 0])
        road = _road("mixed", 0)
        _enter(road)
        with self.assertRaisesRegex(ValueError, "Exit"):
            road.movement(599, [[2, 0]], [2, 1, 0, 0, 1, 0])
        with self.assertRaisesRegex(ValueError, "queue order"):
            road.movement(600, [[2, 1]], [2, 1, 0, 0, 1, 0])

    def test_selected_trajectory_and_brakes(self):
        road = _road("mixed", 0)
        road.rows[1][2:5] = [6, 1, 2]
        road.links[0]["length_mm"] = 7000
        road.links[1]["length_mm"] = 1000
        trace = [
            [1, 0, 5929, 1429],
            [2, 1, 339, 1410],
            [3, 1, 1739, 1400],
            [4, 1, 3139, 1400],
            [5, 1, 4539, 1400],
        ]
        trip = audit._Trajectory(road, {"trajectory": trace, "truck": []})
        for tick in range(1, 6):
            road.leg[1] = 0 if tick == 1 else 1
            trip.observe(tick, road)
        trip.finish()
        road.rows[1][3] = 2
        with self.assertRaisesRegex(ValueError, "tagged brakes"):
            trip.finish()

    def test_truck_identity_and_adjacent_lane_speed(self):
        for truck, speed, error in (
            (0, 1425, None),
            (1, 1425, "passing leader"),
            (0, 1429, "Excess speed"),
        ):
            with self.subTest(truck=truck, speed=speed):
                road = _road()
                _enter(road)
                road.events = iter(PASS)
                road.lane(12, PASS[0][1:])
                camera = audit._Trajectory(
                    road,
                    {
                        "trajectory": [[12, 1, 100000 + speed, speed]],
                        "truck": [[12, truck, 1, 141250, 1250]],
                    },
                )
                camera.link, camera.front, camera.speed = 1, 100000, 1429
                if error:
                    with self.assertRaisesRegex(ValueError, error):
                        camera.observe(12, road)
                else:
                    camera.observe(12, road)

    def test_policy_receipt_rejects_edited_record(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            data = json.dumps(
                {
                    "schema": "citiesspire.policy-day.v1",
                    "mode": "toggle",
                    "west_slot": 1,
                    "trips": [[], []],
                    "events": [[], []],
                }
            ).encode()
            receipt = {
                "mode": "toggle",
                "west_slot": 1,
                "bytes": len(data),
                "sha256": hashlib.sha256(data).hexdigest(),
            }
            path = root / "policy.json"
            path.write_bytes(data)
            audit._read_policy(root, receipt)
            path.write_bytes(data.replace(b"toggle", b"broken"))
            with self.assertRaisesRegex(ValueError, "bytes changed"):
                audit._read_policy(root, receipt)

    def test_preflight_refuses_missing_comparison_changed_slot_and_baseline(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            reports = {}
            for mode in audit.MODES:
                (root / mode).mkdir()
                for name in ("summary.json", "day.jsonl", "policy.json"):
                    if (mode, name) != ("toggle", "policy.json"):
                        (root / mode / name).touch()
                reports[mode] = {
                    "passed": True,
                    "receipt": {"sha256": audit.DAY_SHA256},
                    "policy": {"mode": mode, "west_slot": 1},
                }
            with patch.object(
                audit, "read_report", side_effect=lambda case: reports[case.name]
            ):
                with self.assertRaisesRegex(ValueError, "Missing toggle/policy"):
                    audit.check(root)
                (root / "toggle" / "policy.json").touch()
                reports["toggle"]["policy"]["west_slot"] = 3
                with self.assertRaisesRegex(ValueError, "west_slot"):
                    audit.check(root)
                reports["mandatory"]["receipt"]["sha256"] = "different"
                with self.assertRaisesRegex(ValueError, "#0080"):
                    audit.check(root)
