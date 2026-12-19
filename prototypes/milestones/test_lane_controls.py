"""Controls preserve road continuity and expose invalid edit previews."""

import json
import unittest

import first_network
from lane_controls import ARMS, MOVEMENTS, Rules, change_path, endpoints


class LaneControlsTests(unittest.TestCase):
    def test_defaults_and_immutable_edits(self):
        rules = Rules()
        self.assertEqual(rules.errors(), ())
        self.assertEqual(rules.disconnected(), ())
        self.assertEqual(rules.control("i280"), "yield")
        changed = rules.connect("us101", 1, 1).set_control("i280", "stop")
        self.assertEqual(rules.exit_lane("us101", 1), 0)
        self.assertEqual(changed.exit_lane("us101", 1), 1)
        self.assertEqual(changed.control("i280"), "stop")
        json.dumps(changed.snapshot())

    def test_preview_crossing_convergence_and_lost_connectivity(self):
        rules = Rules().connect("us101", 1, 2)
        self.assertIn("converge", rules.errors()[0])
        rules = rules.connect("us101", 2, 1)
        self.assertIn("cross", rules.errors()[0])
        rules = rules.connect("us101", 1, 0).connect("us101", 2, 0)
        self.assertEqual(rules.errors(), ())
        self.assertEqual(rules.disconnected(), ("us101",))
        with self.assertRaises(ValueError):
            rules.paths("us101", 1, first_network.example(True).hub)

    def test_all_connections_are_continuous_and_inside_box(self):
        hub = first_network.example(True).hub
        assert hub is not None
        for key in MOVEMENTS:
            for lane in (1, 2):
                rules = Rules().connect(key, lane, lane)
                entry, box, departure = rules.paths(key, lane, hub)
                self.assertEqual(entry.points[-1], box.points[0])
                self.assertEqual(box.points[-1], departure.points[0])
                self.assertTrue(all(p.length > 0 for p in (entry, box, departure)))
                for x, y in box.points:
                    self.assertLessEqual(abs(x - hub[0]), first_network.HALF_BOX)
                    self.assertLessEqual(abs(y - hub[1]), first_network.HALF_BOX)
                self.assertEqual(rules.point(key, lane, hub, entry.length), box.at(0))
                self.assertEqual(
                    rules.point(key, lane, hub, entry.length + box.length),
                    departure.at(0),
                )

    def test_shared_lanes_have_identical_geometry(self):
        hub = first_network.example(True).hub
        rules = Rules()
        assert hub is not None
        for origin in ARMS:
            keys = [key for key in MOVEMENTS if endpoints(key)[0] == origin]
            for lane in (1, 2):
                paths = [
                    rules.connect(key, lane, 1).paths(key, lane, hub) for key in keys
                ]
                self.assertIs(paths[0][0], paths[1][0])
        for destination in ARMS:
            keys = [key for key in MOVEMENTS if endpoints(key)[1] == destination]
            for lane in (1, 2):
                paths = [rules.connect(key, 1, lane).paths(key, 1, hub) for key in keys]
                self.assertIs(paths[0][2], paths[1][2])

    def test_bad_inputs_are_rejected(self):
        for lane in (-1, 3, True, 1.0):
            with self.assertRaises(ValueError):
                Rules().connect("us101", lane, 1)
        with self.assertRaises(ValueError):
            Rules().connect("missing", 1, 1)
        with self.assertRaises(ValueError):
            Rules().set_control("us101", "go")

    def test_caller_owned_collections_do_not_mutate_rules(self):
        rows = [list(row) for row in Rules().connections]
        controls = list(Rules().controls)
        # Deliberately pass mutable inputs to verify defensive copying.
        rules = Rules(rows, controls)  # pyright: ignore[reportArgumentType]
        rows[0][1] = 0
        controls[0] = "stop"
        self.assertEqual(rules.exit_lane("us101", 2), 2)
        self.assertEqual(rules.control("bridge"), "priority")

    def test_two_lanes_remain_on_right_side_at_junction_edges(self):
        hub = first_network.example(True).hub
        inward = {"bridge": (0, 1), "us101": (0, -1), "i280": (1, 0)}
        assert hub is not None
        for key in MOVEMENTS:
            origin, destination = endpoints(key)
            for lane in (1, 2):
                entry, _, departure = (
                    Rules().connect(key, lane, lane).paths(key, lane, hub)
                )
                for arm, point, incoming in (
                    (origin, entry.points[-1], True),
                    (destination, departure.points[0], False),
                ):
                    dx, dy = inward[arm]
                    edge = (hub[0] - dx * 30, hub[1] - dy * 30)
                    if not incoming:
                        dx, dy = -dx, -dy
                    signed_offset = (
                        -(point[0] - edge[0]) * dy + (point[1] - edge[1]) * dx
                    )
                    self.assertEqual(signed_offset, 4 if lane == 1 else 12)

    def test_lane_change_joins_target_before_stop_and_retains_initial_position(self):
        hub = first_network.example(True).hub
        for source_lane, target_lane in ((1, 2), (2, 1)):
            source = (
                Rules()
                .connect("to_us101", source_lane, 1)
                .paths("to_us101", source_lane, hub)[0]
            )
            target = (
                Rules()
                .connect("to_us101", target_lane, 1)
                .paths("to_us101", target_lane, hub)[0]
            )
            path = change_path(hub, source_lane, target_lane)
            for remaining in (0, 1, 10, 30, 45):
                self.assertLess(
                    first_network.dist(
                        path.at(path.length - remaining),
                        target.at(target.length - remaining),
                    ),
                    1e-9,
                )
            # Place by the source station, preserving the same physical start
            # even though the lane-change path has a different total length.
            for traveled in (0, 10, 20):
                self.assertLess(
                    first_network.dist(
                        path.at(source.length - 120 + traveled),
                        source.at(source.length - 120 + traveled),
                    ),
                    1e-9,
                )
            # The final segment and its direction match the departure lane.
            self.assertEqual(path.points[-2:], target.points[-2:])
            previous = path.at(path.length - 120)
            for step in range(1, 121):
                point = path.at(path.length - 120 + step)
                self.assertLessEqual(first_network.dist(previous, point), 1.000001)
                previous = point
            self.assertIs(path, change_path(hub, source_lane, target_lane))

    def test_no_change_returns_source_and_invalid_change_is_rejected(self):
        hub = first_network.example(True).hub
        source = Rules().paths("to_us101", 1, hub)[0]
        self.assertIs(change_path(hub, 1, 1), source)
        with self.assertRaises(ValueError):
            change_path(hub, 0, 1)
        with self.assertRaises(ValueError):
            change_path((0, 0), 1, 2)


if __name__ == "__main__":
    unittest.main()
