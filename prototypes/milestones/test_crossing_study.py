"""Check real trip times, view-independent JSON, comparison gates and counters."""

import json
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

from crossing_flow import STEPS, TICKS, run
from crossing_playback import CrossingPlayback
from crossing_study import CASES, Experiment, Measurement
from playtest_events import PlaytestReader
from sim_identity import json_bytes
from turn_export import records


class StudyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.exp = Experiment(42)

    def test_three_complete_runs_and_matched_window(self):
        for case, m in self.exp.arms.items():
            t = m.stats
            self.assertEqual(t["requested"], 64)
            self.assertEqual(t["paired"], 64)
            self.assertEqual(t["final_completed"], 64)
            self.assertEqual(t["final_unfinished"], 0)
            self.assertEqual(t["completed"] + t["unfinished"] + t["unserved"], 64)
            self.assertEqual(
                t["completed"],
                sum(d["exit_step"] <= TICKS * STEPS for d in m.departures.values()),
            )
            self.assertEqual(t["exits_per_tick"], t["completed"] / 90)
            self.assertGreater(t["last_exit"], 90)
            by_route = t["routes"]
            self.assertEqual(sum(s["assigned"] for s in by_route.values()), 64)
            self.assertEqual(
                sum(s["exited_at_checkpoint"] for s in by_route.values()),
                t["completed"],
            )
            self.assertAlmostEqual(sum(s["share"] for s in by_route.values()), 1.0)
            completed = [d for f in m.result.frames for d in f["departures"]]
            travel = sorted(
                d["exit_step"] / STEPS - m.by_id[d["id"]]["arrival"] for d in completed
            )
            self.assertAlmostEqual(t["matched_mean"], sum(travel) / 64)
            self.assertAlmostEqual(t["matched_p95"], travel[60])
            self.assertAlmostEqual(
                t["last_exit"], max(d["exit_step"] for d in completed) / STEPS
            )
            self.assertEqual(
                [t["completed"], t["entry_peak"], t["after_peak"]],
                {"base": [26, 32, 10], "wide": [26, 28, 24], "gate": [27, 23, 28]}[
                    case
                ],
            )
            for stage in ("entry", "after"):
                name = stage + "_peak"
                self.assertEqual(t[name], max(v[stage] for v in m.trend[: TICKS + 1]))
            self.assertEqual(by_route["gate"]["assigned"], 22 if case == "gate" else 0)

    def test_matched_identity_and_disconnected_network(self):
        blank = run(42, "gate", outage=True)
        result = Measurement("gate", blank)
        self.assertEqual(result.stats["unserved"], 64)
        self.assertEqual(result.stats["unfinished"], 0)
        self.assertEqual(result.stats["completed"], 0)
        self.assertIsNone(result.stats["p95"])
        self.assertIsNone(result.stats["last_exit"])
        self.assertIsNone(result.stats["routes"]["bay"]["share"])

        def simulate(seed, case):
            return blank if case == "gate" else self.exp.arms[case].result

        experiment = Experiment(42, runner=simulate)
        self.assertFalse(experiment.common)
        for arm in experiment.arms.values():
            self.assertIsNone(arm.stats["matched_mean"])
            self.assertIsNone(arm.stats["matched_p95"])
            self.assertEqual(arm.stats["paired"], 0)

    def test_fail_closed_for_changed_inputs_or_incomplete_evidence(self):
        base = self.exp.arms["base"].result
        for changed in (
            replace(base, layout={**base.layout, "signal_plan": {}}),
            replace(base, requests=base.requests[:-1]),
        ):
            with self.assertRaisesRegex(ValueError, "Demand or signal"):
                Experiment(
                    runner=lambda _, c, result=changed: base if c == "base" else result
                )
        with self.assertRaises(ValueError):
            Measurement("base", replace(base, frames=base.frames[:TICKS]))
        frame = base.frames[1]
        invalid = [
            base.frames[0],
            dict(frame, vehicles=frame["vehicles"] * 2),
            *base.frames[2:],
        ]
        with self.assertRaisesRegex(ValueError, "Duplicate vehicle"):
            Measurement("base", replace(base, frames=invalid))

    def test_both_directions_use_the_fixed_signals_and_stable_ids(self):
        baseline = self.exp.arms["base"].result.layout
        lanes = {v["id"] for v in baseline["segments"]}
        for arm in self.exp.arms.values():
            layout = arm.result.layout
            self.assertEqual(layout["nodes"], baseline["nodes"])
            self.assertTrue(lanes <= {link["id"] for link in layout["segments"]})
            self.assertEqual(
                len(layout["segments"]), 2 * sum(layout["lanes_per_direction"].values())
            )
            for f in arm.result.frames:
                self.assertEqual(len(f["junctions"]), 4)
                for node, info in zip(f["junctions"], layout["nodes"], strict=True):
                    self.assertEqual(node["id"], info["id"])
                    phases = self.exp.timing["phases"][
                        int(info["position"] == "downstream")
                    ]
                    self.assertEqual(node["greens"], phases[f["tick"] % len(phases)])
                    self.assertTrue(all(v["id"] in arm.by_id for v in node["vehicles"]))
            for f in arm.result.frames:
                for event in f["events"]:
                    if event["event"] == "route chosen":
                        scores = event["estimated_ticks_to_far_shore"]
                        self.assertEqual(event["route"], min(scores, key=scores.get))

    def test_replay_seek_and_tracking_do_not_change_turns(self):
        with tempfile.TemporaryDirectory() as td:
            p = CrossingPlayback(self.exp, td)
            self.addCleanup(p.finish, "window_close")
            p.toggle()
            p.seek(p.arm.end, guided=True)
            self.assertEqual(p.tick, p.arm.peak("entry")["tick"])
            self.assertFalse(p.running)
            p.toggle()
            p.seek(p.arm.end, guided=True)
            self.assertEqual(p.tick, TICKS)
            selected = p.identity
            p.select("gate")
            self.assertEqual(p.tick, TICKS)
            self.assertEqual(p.identity, selected)
            self.assertEqual(p.arm.routes[selected], "gate")
            p.follow(1)
            p.seek(5)
            p.seek(p.arm.end)
            original = p.trace
            self.assertIsNone(original.turn_error)
            p.toggle()
            p.follow(1)
            p.seek(p.arm.end)
            self.assertEqual(p.session, original.session_id)
            self.assertNotEqual(p.trace.run_id, original.run_id)
            assert original.turn_path is not None
            assert p.trace.turn_path is not None
            self.assertTrue(
                original.turn_path.read_bytes() == p.trace.turn_path.read_bytes()
            )
            tick = -1
            with original.turn_path.open("rb") as file:
                for tick, (line, row) in enumerate(
                    zip(file, records(original.path), strict=True)
                ):
                    self.assertEqual(row["tick"], tick)
                    self.assertEqual(json_bytes(row) + b"\n", line)
                    self.assertNotIn("focus", row)
                    if not tick:
                        setup = json.loads(line)["setup"]
                        self.assertEqual(setup["layout"]["signal_plan"]["cycle"], 24)
                        self.assertEqual(len(setup["demand"]), 64)
                        self.assertNotIn("elapsed_ns", setup)
            self.assertEqual(tick, p.arm.end)
            assert p.session is not None
            reader = PlaytestReader(Path(td), p.session)
            notices = [msg for _ in range(10) for msg in reader.poll()]
            self.assertIn("crossing_case=gate", notices[-1])
            self.assertIn("current_gate_trips=22", notices[-1])
            self.assertIn("current_completed_at_90=27", notices[-1])
            self.assertIn("base_completed_at_90=26", notices[-1])
            self.assertNotIn("estimated_ticks_to_far_shore", notices[-1])

    def test_interpolation_uses_substep_events_without_mutating_turns(self):
        with tempfile.TemporaryDirectory() as td:
            p = CrossingPlayback(self.exp, td)
            try:
                for case in CASES:
                    p.start(case)
                    p.toggle()
                    for t in range(1, p.arm.end):
                        p.seek(t)
                        p.toggle()
                        before = json_bytes(p.frame)
                        next_deck = {
                            v["id"]: v["progress"]
                            for v in p.arm.result.frames[t + 1]["vehicles"]
                            if v["stage"] == "bridge"
                        }
                        shown = {
                            v["id"]: v["progress"]
                            for v in p.display(1)["vehicles"]
                            if v["stage"] == "bridge"
                        }
                        self.assertEqual(next_deck.keys(), shown.keys())
                        for identity, value in shown.items():
                            self.assertAlmostEqual(next_deck[identity], value)
                        self.assertEqual(json_bytes(p.frame), before)
            finally:
                p.finish("window_close")
