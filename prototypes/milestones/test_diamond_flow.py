"""Conservation, finite storage and deterministic locked-lane traffic checks."""

import itertools
import unittest

from diamond_flow import Trial, demand
from diamond_network import MOVEMENTS, STOCK


class DiamondFlowTests(unittest.TestCase):
    def test_matched_demand(self):
        requests = demand(42)
        self.assertEqual(requests, demand(42))
        self.assertEqual(len({r["id"] for r in requests}), len(requests))
        self.assertEqual(
            [(r["origin"], r["destination"]) for r in requests[:12]], list(MOVEMENTS)
        )
        for request in requests:
            self.assertEqual(request["arrival"], request["created_tick"])
            self.assertEqual(request["created_substep"], 0)

    def test_drain_replay_and_legal_locked_paths(self):
        for seed in (0, 42, 713):
            for design in (STOCK, STOCK.without_ramp("eb_off")):
                trial = Trial(seed, design)
                self.assertEqual(trial.frames, Trial(seed, design).frames)
                self.assertEqual(trial.frames[-1]["counts"]["unfinished"], 0)
                self.assertGreater(trial.frames[-1]["counts"]["spillback"], 0)
                self.assertGreater(max(f["counts"]["queued"] for f in trial.frames), 0)
                for request in trial.requests:
                    out = trial.outcomes[request["slot"]]
                    route = design.route(request["origin"], request["destination"])
                    self.assertEqual(out["planned"], list(route or ()))
                    self.assertEqual(out["path"], list(route or ()))
                    if route:
                        self.assertTrue(trial.network.legal(tuple(out["path"])))
                        self.assertEqual(out["status"], "completed")
                    else:
                        self.assertEqual(out["status"], "unserved")

    def test_frames_preserve_storage_spacing_and_signal_reservations(self):
        trial = Trial(42, STOCK)
        previous = {}
        for frame in trial.frames:
            counts = frame["counts"]
            self.assertEqual(
                counts["requested"],
                counts["completed"] + counts["unfinished"] + counts["unserved"],
            )
            for key, link in trial.network.links.items():
                occupants = [
                    v
                    for v in frame["vehicles"]
                    if v["link"] == key and not v["crossing"]
                ]
                reservations = [
                    v for v in frame["vehicles"] if v["next"] == key and v["crossing"]
                ]
                self.assertLessEqual(len(occupants) + len(reservations), link.capacity)
                positions = sorted(v["progress"] for v in occupants)
                for left, right in itertools.pairwise(positions):
                    self.assertGreaterEqual(right - left + 1e-9, 1 / link.capacity)
            for event in frame["events"]:
                if event["event"] == "cross" and event["junction"] in ("A", "B"):
                    vehicle = next(
                        v for v in frame["vehicles"] if v["slot"] == event["slot"]
                    )
                    phase = (
                        "ramp" if vehicle["link"] in ("eb_off", "wb_off") else "surface"
                    )
                    self.assertEqual(frame["green"][event["junction"]], phase)
            for vehicle in frame["vehicles"]:
                old = previous.get(vehicle["slot"])
                if old and old["link"] != vehicle["link"]:
                    self.assertTrue(old["crossing"])
                    self.assertEqual(old["next"], vehicle["link"])
                    self.assertEqual(vehicle["progress"], 0)
            previous = {v["slot"]: v for v in frame["vehicles"]}


if __name__ == "__main__":
    unittest.main()
