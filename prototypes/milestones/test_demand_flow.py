"""Physical access, unserved demand and exact optional crossing measurements."""

import unittest
from itertools import pairwise

import crossing_flow
import lane_flow
from lane_controls import Rules
from turn import vehicle_id


def trip(slot, access):
    return {
        "id": vehicle_id(17, slot),
        "slot": slot,
        "kind": "car",
        "direction": "out",
        "arrival": 0,
        "origin": "home",
        "destination": "work",
        "access_ticks": access,
        "purpose": "work",
        "from_id": "home",
        "to_id": "work",
        "due_tick": 60,
    }


class DemandFlowTests(unittest.TestCase):
    def test_egress_delays_admission_and_forecast(self):
        request = trip(1, {"gate": 2})
        baseline = crossing_flow.run(17, "gate", requests=[request])
        request["egress_ticks"] = {"gate": 5}
        result = crossing_flow.run(17, "gate", requests=[request], measure=True)
        chosen = next(
            e
            for f in result.frames
            for e in f["events"]
            if e["event"] == "route chosen"
        )
        self.assertEqual(chosen["estimated_ticks_to_downstream"], {"gate": 23})
        egress_frames = [
            f
            for f in result.frames
            if any(v["stage"] == "egress" for v in f["vehicles"])
        ]
        self.assertEqual(len(egress_frames), 5)
        self.assertTrue(all(not f["vehicles"][0]["stopped"] for f in egress_frames))
        self.assertGreaterEqual(result.frames[-1]["tick"], baseline.frames[-1]["tick"])

    def test_detector_participants_and_exact_stopped_substeps(self):
        stream = lane_flow.iter_frames(
            17,
            Rules(),
            (616, 424),
            signal=lambda step, origin: False,
            ticks=80,
            measure=True,
        )
        total = 0
        exposed = False
        for index, frame in enumerate(stream):
            if index:
                total += len(frame["stopped_ids"])
            self.assertAlmostEqual(frame["waiting"] * crossing_flow.STEPS, total)
            self.assertLessEqual(set(frame["spill_ids"]), set(frame["stopped_ids"]))
            exposed |= bool(frame["spill_ids"])
        self.assertTrue(exposed)

    def test_access_controls_choice_and_physical_arrival(self):
        request = trip(1, {"gate": 2})
        result = crossing_flow.run(17, "gate", requests=[request], measure=True)
        events = [e for f in result.frames for e in f["events"]]
        chosen = next(e for e in events if e["event"] == "route chosen")
        entered = next(e for e in events if e["event"] == "deck entered")
        self.assertEqual(chosen["route"], "gate")
        self.assertEqual(chosen["estimated_ticks_to_far_shore"], {"gate": 18})
        self.assertEqual(entered["step"] - chosen["step"], 2 * crossing_flow.STEPS)

    def test_unreachable_requests_never_activate(self):
        requests = [trip(0, {}), trip(1, {"gate": 2})]
        result = crossing_flow.run(17, "base", requests=requests, measure=True)
        self.assertEqual(result.unserved, [t["id"] for t in requests])
        self.assertTrue(all(not f["vehicles"] for f in result.frames))
        self.assertTrue(all(not f["events"] for f in result.frames))
        self.assertEqual(
            result.frames[-1]["wait_steps"], dict.fromkeys(result.unserved, 0)
        )

    def test_measurements_do_not_change_motion(self):
        requests = [trip(n, {"bay": 1}) for n in (1, 2, 4, 5, 7, 8)]
        plain = crossing_flow.run(17, "base", requests=requests)
        measured = crossing_flow.run(17, "base", requests=requests, measure=True)
        for before, after in zip(plain.frames, measured.frames, strict=True):
            self.assertEqual(
                before,
                {
                    k: v
                    for k, v in after.items()
                    if k not in ("wait_steps", "spill_steps")
                },
            )
        self.assertEqual(
            measured.frames[0]["wait_steps"],
            dict.fromkeys((t["id"] for t in requests), 0),
        )
        final = measured.frames[-1]
        self.assertEqual(final["completed"], len(requests))
        self.assertGreater(sum(final["wait_steps"].values()), 0)
        for a, b in pairwise(measured.frames):
            for identity in final["wait_steps"]:
                self.assertLessEqual(
                    a["wait_steps"][identity], b["wait_steps"][identity]
                )
                self.assertLessEqual(
                    b["spill_steps"][identity], b["wait_steps"][identity]
                )


if __name__ == "__main__":
    unittest.main()
