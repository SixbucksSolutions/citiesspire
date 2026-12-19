"""End-to-end parity, worker-independent observations and bounded chat output."""

import json
import shutil
import unittest
from concurrent.futures import CancelledError
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from unittest.mock import patch

from binding_replay import run
from binding_stdio import StdioTransport
from binding_study import PROOFS, compare, experiment, verify
from binding_wire import Session, WireError
from playtest_events import PlaytestReader
from run_trace import RunTrace
from sim_identity import json_bytes
from test_binding_replay import exchange
from turn_export import records


class StudyTests(unittest.TestCase):
    def test_transport_independent_checks_and_distinct_outcomes(self):
        result = compare(42, session_factory=lambda: Session(exchange=exchange))
        self.assertEqual(result["matches"], dict.fromkeys(PROOFS, 60))
        summary = result["summary"]
        self.assertEqual(
            (summary["observer"], summary["stock"], summary["changed"]),
            ("surface", "surface", "freeway"),
        )
        self.assertEqual((summary["matched"], summary["total"]), (300, 300))
        self.assertEqual((summary["cut"], summary["first_change"]), (29, 30))
        self.assertEqual((summary["completed"], summary["unfinished"]), (87, 3))
        self.assertEqual((summary["gainers"], summary["losers"]), (0, 10))
        self.assertAlmostEqual(summary["ticks_lost"], 71 / 12)

    @unittest.skipUnless(shutil.which("node"), "Rule lab example requires Node.js")
    def test_real_js_trace_matches_injected_transport(self):
        with TemporaryDirectory() as folder:
            trace = RunTrace(42, True, Path(folder))
            reader = PlaytestReader(Path(folder), trace.session_id)
            result = experiment("compare", 42, trace)
            self.assertTrue(trace.closed)
            assert trace.path is not None and trace.turn_path is not None
            self.assertIsNone(trace.turn_error)
            projected = list(records(trace.path))
            self.assertEqual(len(projected), 60)
            self.assertEqual(
                trace.turn_path.read_bytes(),
                b"".join(json_bytes(r) + b"\n" for r in projected),
            )
            self.assertEqual(
                projected[28]["state"]["reference"], projected[28]["state"]["candidate"]
            )
            self.assertNotEqual(
                projected[29]["state"]["reference"], projected[29]["state"]["candidate"]
            )
            (msg,) = reader.poll()
            self.assertIn("binding_matched=300", msg)
            self.assertIn("binding_first_change=30", msg)
            self.assertNotIn("reason", msg)
            local = RunTrace(42, True, Path(folder))
            with patch(
                "binding_study.compare",
                side_effect=lambda seed, trace, **kwargs: compare(
                    seed,
                    trace=trace,
                    session_factory=lambda: Session(exchange=exchange),
                ),
            ):
                self.assertEqual(result, experiment("compare", 42, local))
            assert local.turn_path is not None
            self.assertEqual(local.turn_path.read_bytes(), trace.turn_path.read_bytes())

    def test_failed_delivery_does_not_fabricate_a_comparison(self):
        with TemporaryDirectory() as folder:
            trace = RunTrace(42, True, Path(folder))
            with (
                patch.object(
                    StdioTransport,
                    "__call__",
                    side_effect=WireError("timeout", "Timed out"),
                ),
                self.assertRaises(WireError),
            ):
                experiment("compare", 42, trace)
            self.assertTrue(trace.closed)
            self.assertIsNone(trace.turn_path)
            assert trace.path is not None
            row = json.loads(trace.path.read_bytes().splitlines()[-1])
            self.assertEqual(row["reason"], "error")
            self.assertNotIn("result", row)

    def test_close_prevents_new_batches_and_never_reports_success(self):
        for mode in ("compare", "faults", "batch"):
            with self.subTest(mode=mode), TemporaryDirectory() as folder:
                stop = Event()
                trace = RunTrace(42, True, Path(folder))

                def first(request, stop=stop):
                    stop.set()
                    return exchange(request)

                with (
                    patch.object(StdioTransport, "__call__", side_effect=first) as send,
                    self.assertRaises(CancelledError),
                ):
                    experiment(mode, 42, trace, stop=stop)
                send.assert_called_once()
                self.assertTrue(trace.closed)
                assert trace.path is not None
                self.assertEqual(
                    json.loads(trace.path.read_bytes().splitlines()[-1])["reason"],
                    "window_close",
                )

    def test_close_after_session_creation_prevents_fork_exchange(self):
        stop = Event()

        def close_before_fork(seed, **kwargs):
            if kwargs.get("session") is not None:
                stop.set()
            return run(seed, **kwargs)

        with (
            patch("binding_study.run", side_effect=close_before_fork),
            patch.object(StdioTransport, "__call__") as send,
            self.assertRaises(CancelledError),
        ):
            experiment("compare", 42, stop=stop)
        send.assert_not_called()

    def test_first_divergent_pair_retained(self):
        with TemporaryDirectory() as folder:
            ref, modified = run(42), run(42, model="limit0.v1")
            with self.assertRaisesRegex(ValueError, "tick 30"):
                verify("custom", ref, modified, Path(folder))
            (evidence,) = Path(folder).iterdir()
            self.assertEqual((evidence / "reference.jsonl").read_bytes(), ref.turns[29])
            self.assertEqual(
                (evidence / "candidate.jsonl").read_bytes(), modified.turns[29]
            )

    def test_diagnostic_modes_are_not_turns(self):
        for mode, field, source, rows in (
            ("faults", "passed", "faults", [{"passed": True}]),
            ("batch", "largest", "benchmark", [{"size": 64, "node_ms": 123.45}]),
        ):
            with self.subTest(mode=mode), TemporaryDirectory() as folder:
                trace = RunTrace(42, True, Path(folder))
                reader = PlaytestReader(Path(folder), trace.session_id)
                with patch("binding_lab." + source, return_value=rows):
                    experiment(mode, 42, trace)
                self.assertTrue(trace.closed)
                self.assertIsNone(trace.turn_path)
                (msg,) = reader.poll()
                self.assertIn("binding_" + field + "=", msg)
                self.assertNotIn("123.45", msg)
                self.assertNotIn("binding_matched", msg)

    def test_untrusted_peer_text_stays_out_of_notices(self):
        with TemporaryDirectory() as folder:
            trace = RunTrace(42, True, Path(folder))
            reader = PlaytestReader(Path(folder), trace.session_id)
            trace.emit("run_start", 0, scenario="rule_lab")
            trace.finish(
                "complete",
                60,
                binding={
                    "mode": "compare",
                    "matched": True,
                    "first_change": "do not send",
                    "observer": "surface with extras",
                    "changed": "freeway",
                    "stock": "bad",
                    "total": 300,
                },
            )
            (msg,) = reader.poll()
            self.assertTrue(
                msg.endswith(
                    "binding_mode=compare binding_total=300 binding_changed=freeway"
                )
            )
