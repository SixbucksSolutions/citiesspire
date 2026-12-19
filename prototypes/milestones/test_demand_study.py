"""Checks of the input intervention, service accounting and client fidelity."""

import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from crossing_playback import deck_frame
from demand_playback import DemandPlayback
from demand_replay import headless_turns, verify
from demand_study import (
    CASES,
    PURPOSES,
    STEPS,
    TICKS,
    WINDOWS,
    DemandRun,
    Study,
    generate,
    identity_rows,
    sites,
)
from playtest_events import PlaytestReader
from sim_identity import json_bytes, parse_id
from turn_export import records


class DemandStudyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.study = Study(42)

    def test_seeded_departure_windows_and_site_ids(self):
        baseline = sites(42, "base")
        requests = generate(42, baseline)
        self.assertEqual(generate(42, baseline), requests)
        self.assertNotEqual(generate(43, sites(43, "base")), requests)
        self.assertEqual(len({r["request_id"] for r in requests}), 72)
        self.assertEqual(len({r["id"] for r in requests}), 72)
        self.assertTrue(
            {r["request_id"] for r in requests}.isdisjoint({r["id"] for r in requests})
        )
        for key, (n, start, stop, limit) in WINDOWS.items():
            group = [t for t in requests if t["purpose"] == key]
            self.assertEqual(len(group), n)
            for trip in group:
                self.assertTrue(start <= trip["arrival"] < stop)
                self.assertEqual(
                    trip["due_step"], round(trip["arrival"] * STEPS) + limit * STEPS
                )
                self.assertEqual(parse_id(trip["request_id"], "request").version, 4)
                self.assertEqual(trip["kind"] == "truck", key == "freight")
        self.assertEqual(
            {r["from_id"] for r in requests} | {r["to_id"] for r in requests},
            {s["id"] for s in baseline},
        )

    def test_only_the_relocated_site_changes_connector_costs(self):
        base = self.study.base
        for key in ("jobs", "freight"):
            moved = self.study.runs[key]
            self.assertEqual(base.result.layout, moved.result.layout)
            self.assertEqual(
                identity_rows(base.result.requests),
                identity_rows(moved.result.requests),
            )
            edited = [b for a, b in zip(base.sites, moved.sites, strict=True) if a != b]
            self.assertEqual([s["key"] for s in edited], [key])
            self.assertTrue(edited[0]["moved"])
            self.assertEqual(edited[0]["zone"], "north")
            for a, b in zip(base.result.requests, moved.result.requests, strict=True):
                self.assertEqual(a != b, edited[0]["id"] in (a["to_id"], a["from_id"]))
                if a != b:
                    changed = "egress_ticks" if key == "jobs" else "access_ticks"
                    self.assertEqual({k for k in a if a[k] != b[k]}, {changed})
                    self.assertLess(b[changed]["gate"], b[changed]["bay"])

    def test_accounting_per_purpose_and_time_window(self):
        for run in self.study.runs.values():
            for f in run.result.frames:
                rows = f["by_purpose"]
                for key in rows["all"].keys() - {"mean"}:
                    self.assertAlmostEqual(
                        rows["all"][key], sum(rows[group][key] for group in PURPOSES)
                    )
                self.assertEqual(rows["all"]["completed"], f["completed"])
                for m in rows.values():
                    self.assertEqual(
                        m["requested"], m["completed"] + m["unfinished"] + m["unserved"]
                    )
                    self.assertEqual(
                        m["requested"],
                        m["bay"] + m["gate"] + m["unassigned"] + m["unserved"],
                    )
                    self.assertLessEqual(m["spillback"], m["waiting"])
                    self.assertLessEqual(m["missed"], m["completed"])
                    self.assertEqual(m["mean"] is None, m["completed"] == 0)
            self.assertEqual(run.snapshot(TICKS)["by_purpose"]["all"]["completed"], 26)
            totals = run.summary()["final"]
            self.assertEqual(totals["all"]["completed"], 72)
            for key in PURPOSES:
                departures = [
                    d
                    for f in run.result.frames
                    for d in f["departures"]
                    if d["id"] in run.groups[key]
                ]
                actual = sum(
                    d["exit_step"] > run.by_id[d["id"]]["due_step"] for d in departures
                )
                self.assertEqual(totals[key]["missed"], actual)
                self.assertAlmostEqual(
                    totals[key]["mean"],
                    sum(
                        d["exit_step"] / STEPS - run.by_id[d["id"]]["arrival"]
                        for d in departures
                    )
                    / len(departures),
                )

    def test_shared_queues_change_unmoved_trips(self):
        base = self.study.base
        jobs = self.study.runs["jobs"]
        freight = self.study.runs["freight"]
        self.assertEqual(jobs.summary()["final"]["commute"]["gate"], 18)
        self.assertEqual(base.summary()["final"]["commute"]["gate"], 9)
        changed = [
            i
            for i in jobs.groups["shop"]
            if jobs.measurement.routes[i] != base.measurement.routes[i]
        ]
        self.assertEqual(len(changed), 9)
        self.assertTrue(all(jobs.by_id[i] == base.by_id[i] for i in changed))
        self.assertEqual(freight.summary()["final"]["freight"]["gate"], 16)
        self.assertEqual(base.summary()["final"]["freight"]["gate"], 5)

    def test_disconnected_shops_count_as_unserved(self):
        run = DemandRun(42, "base", disconnected=("shops",))
        row = run.summary()["final"]["shop"]
        self.assertEqual(row["unserved"], 20)
        self.assertEqual(
            sum(
                row[key]
                for key in (
                    "missed",
                    "completed",
                    "unfinished",
                    "waiting",
                    "spillback",
                    "bay",
                    "gate",
                )
            ),
            0,
        )
        self.assertEqual(run.summary()["final"]["all"]["completed"], 52)
        self.assertTrue(
            all(
                v["purpose"] != "shop" for f in run.result.frames for v in f["vehicles"]
            )
        )

    def test_playback_matches_headless_across_layouts(self):
        with TemporaryDirectory() as folder:
            p = DemandPlayback(self.study, folder)
            assert p.session is not None
            reader = PlaytestReader(Path(folder), p.session)
            try:
                for case in CASES:
                    if case != "base":
                        p.start(case)
                    p.toggle()
                    p.seek(p.run.end, guided=True)
                    self.assertEqual(p.tick, TICKS)
                    self.assertFalse(p.running)
                    p.focus("shop", 3)
                    p.seek(4)
                    p.seek(p.run.end)
                    self.assertTrue(p.complete)
                    self.assertIsNone(p.trace.turn_error)
                    proof = verify(p.trace.turn_path, evidence=folder)
                    self.assertTrue(proof["identical"])
                    self.assertEqual(proof["matched"], p.run.end + 1)
                    self.assertEqual(proof["measures"], p.run.summary())
                    assert p.trace.turn_path is not None
                    with p.trace.turn_path.open("rb") as data:
                        for raw, exported in zip(
                            data, records(p.trace.path), strict=True
                        ):
                            self.assertEqual(raw, json_bytes(exported) + b"\n")
                    notes = [n for _ in range(10) for n in reader.poll()]
                    self.assertIn(f"demand_case={case} ", notes[-1])
                    self.assertIn("current_all_completed=72", notes[-1])
                    self.assertIn("demand_focus=shop", notes[-1])
                    self.assertNotIn(p.identity, notes[-1])
            finally:
                p.finish("window_close")

    def test_first_mismatch_saved_and_missing_or_extra_turn_rejected(self):
        run = self.study.base
        with (
            TemporaryDirectory() as temp,
            patch("demand_replay.DemandRun", return_value=run),
        ):
            path = Path(temp) / "test.jsonl"
            rows = list(headless_turns(run))
            change = json.loads(rows[17])
            change["state"]["sample"]["by_purpose"]["shop"]["missed"] += 1
            edited = json_bytes(change) + b"\n"
            for expected, lines in (
                (17, rows[:17] + [edited] + rows[18:]),
                (55, rows[:55]),
                (len(rows), rows + [rows[-1]]),
            ):
                path.write_bytes(b"".join(lines))
                proof = verify(path, evidence=temp)
                self.assertFalse(proof["identical"])
                self.assertNotIn("measures", proof)
                self.assertEqual(proof["first_difference"]["tick"], expected)
                folder = Path(proof["first_difference"]["evidence"])
                self.assertEqual(
                    (folder / "reference.jsonl").read_bytes(),
                    rows[expected] if expected < len(rows) else b"",
                )
                self.assertEqual(
                    (folder / "candidate.jsonl").read_bytes(),
                    lines[expected] if expected < len(lines) else b"",
                )

    def test_focus_follows_identity_and_cannot_change_output(self):
        with TemporaryDirectory() as td:
            p = DemandPlayback(self.study, td)
            try:
                p.select("jobs")
                p.focus("shop")
                self.assertTrue(p.switcher())
                identity = p.identity
                self.assertEqual(p.purpose, "shop")
                self.assertNotEqual(
                    p.run.measurement.routes[identity],
                    self.study.base.measurement.routes[identity],
                )
                p.seek(p.deck_tick())
                sample = json_bytes(p.frame)
                shown = deck_frame(p.run.measurement, p.tick, 0.5)
                self.assertTrue(
                    any(
                        v["id"] == identity and v["stage"] == "bridge"
                        for v in shown["vehicles"]
                    )
                )
                self.assertEqual(sample, json_bytes(p.frame))
                p.seek(p.run.end)
                previous = p.trace.turn_path
                p.toggle()
                p.focus("freight", 2)
                p.seek(p.run.end)
                assert previous is not None
                assert p.trace.turn_path is not None
                self.assertTrue(previous.read_bytes() == p.trace.turn_path.read_bytes())
                p.select("base")
                self.assertEqual(p.tick, p.run.end)
            finally:
                p.finish("window_close")
