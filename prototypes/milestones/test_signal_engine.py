"""Optional signal permissions and per-approach committed accounting."""

import unittest

import lane_flow
from lane_controls import Rules
from scaling_corridor import HUB, STEPS, TICKS, Corridor


class SignalEngineTests(unittest.TestCase):
    def test_red_prevents_entries_and_approach_accounting(self):
        trips = lane_flow.demand(42)
        originals = [dict(t) for t in trips]
        frames = lane_flow.iter_frames(
            42, Rules(), HUB, trips=trips, signal=lambda step, origin: False
        )
        next(frames)
        waiting = dict.fromkeys(("us101", "bridge", "i280"), 0)
        stops = dict.fromkeys(waiting, 0)
        spill_ticks = dict.fromkeys(waiting, 0)
        previous = set()
        finished = set()
        for step, frame in enumerate(frames, 1):
            self.assertIsNone(frame["owner"])
            self.assertFalse(any(v["reserved"] for v in frame["vehicles"]))
            visible = {v["id"] for v in frame["vehicles"]}
            finished.update(d["id"] for d in frame["departures"])
            stopped = {v["id"] for v in frame["vehicles"] if v["speed"] == 0}
            stopped.update(
                t["id"]
                for t in originals
                if t["arrival"] * STEPS <= step
                and t["id"] not in visible
                and t["id"] not in finished
            )
            for origin in waiting:
                members = {t["id"] for t in originals if t["origin"] == origin}
                current = stopped & members
                waiting[origin] += len(current)
                stops[origin] += len(current - previous)
                metrics = frame["approaches"][origin]
                self.assertEqual(metrics["waiting"], waiting[origin] / STEPS)
                self.assertEqual(metrics["stops"], stops[origin])
                spill_ticks[origin] += metrics["spilling"]
                self.assertEqual(metrics["spillback"], spill_ticks[origin] / STEPS)
                self.assertEqual(metrics["queued"], len(current))
                self.assertEqual(metrics["requested"], len(members))
                self.assertEqual(
                    metrics["completed"] + metrics["unfinished"] + metrics["unserved"],
                    len(members),
                )
            self.assertAlmostEqual(
                sum(m["waiting"] for m in frame["approaches"].values()),
                frame["waiting"],
            )
            previous = stopped

    def test_clearance_after_permission_removed(self):
        allowed = True
        pair = Corridor(42, 0, signal=lambda *_: allowed, background_count=0)
        reserved = None
        cleared = False

        def observe(step, a, b, link):
            nonlocal allowed, reserved, cleared
            if reserved is None and a["owner"] is not None:
                reserved = a["owner"]
                allowed = False
            elif reserved is not None:
                self.assertIn(a["owner"], (None, reserved))
                if a["owner"] is None:
                    cleared = True

        for _ in range(TICKS):
            pair.advance(observe)
        self.assertIsNotNone(reserved)
        self.assertTrue(cleared)

    def test_pair_api_and_conservation(self):
        calls = []
        pair = Corridor(
            42,
            0,
            signal=lambda junction, step, origin: (
                calls.append((junction, step, origin)) or True
            ),
        )
        expected = [t for t in lane_flow.demand(100042) if t["origin"] != "bridge"][:16]
        self.assertEqual(pair.requests[1], expected)
        self.assertTrue(all("_path" not in t for group in pair.requests for t in group))
        snapshots = []

        def observe(step, a, b, link):
            snapshots.append(step)
            for frame in (a, b):
                self.assertEqual(
                    sum(m["queued"] for m in frame["approaches"].values()),
                    frame["queued"],
                )
                self.assertAlmostEqual(
                    sum(m["waiting"] for m in frame["approaches"].values()),
                    frame["waiting"],
                )

        for _ in range(TICKS):
            frame = pair.advance(observe)
            self.assertEqual(
                frame["requested"],
                frame["completed"]
                + sum(j["unfinished"] for j in frame["junctions"])
                + frame["link_queued"],
            )
        self.assertEqual(snapshots, list(range(1, TICKS * STEPS + 1)))
        self.assertTrue(calls)
        self.assertTrue(
            all(
                j in (0, 1)
                and 1 <= s <= TICKS * STEPS
                and o in ("us101", "bridge", "i280")
                for j, s, o in calls
            )
        )

    def test_red_priority_cannot_hold_green_yield(self):
        frames = lane_flow.iter_frames(
            42, Rules(), HUB, signal=lambda step, origin: origin == "i280"
        )
        admitted = set()
        for frame in frames:
            for vehicle in frame["vehicles"]:
                if vehicle["reserved"]:
                    self.assertEqual(vehicle["origin"], "i280")
                    admitted.add(vehicle["id"])
        self.assertTrue(admitted)

    def test_green_cannot_bypass_exit_storage(self):
        pair = Corridor(42, 1, signal=lambda *_: True)
        checked = []

        def observe(step, a, b, link):
            if step < 18 * STEPS:
                for vehicle in a["vehicles"]:
                    if vehicle["destination"] == "bridge":
                        self.assertFalse(vehicle["reserved"])
                        checked.append(vehicle["id"])

        for _ in range(18):
            pair.advance(observe)
        self.assertTrue(checked)

    def test_unsignalized_frames_have_no_signal_metrics(self):
        pair = Corridor(42, 0)
        self.assertEqual(len(pair.requests[1]), 2)
        self.assertTrue(
            all("approaches" not in frame for frame in pair.advance()["junctions"])
        )


if __name__ == "__main__":
    unittest.main()
