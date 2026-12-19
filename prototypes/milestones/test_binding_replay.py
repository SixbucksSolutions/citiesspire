"""Canonical traffic comparisons for the portable detour boundary."""

import copy
import unittest
from dataclasses import asdict
from unittest.mock import patch

import binding_replay
from binding_replay import run
from binding_wire import Session, WireError
from detour import Observation, stock
from example_policy import SurfaceLimit
from traffic_checkpoint import checkpoint, restore


def exchange(request):
    reply = copy.deepcopy(request)
    if request["operation"] == "observe":
        reply["items"] = [
            {"id": row["id"], "seen": row["event"]["route"]} for row in request["items"]
        ]
    else:
        policy = SurfaceLimit(0) if request["model"] == "limit0.v1" else stock
        reply["items"] = [
            {"id": row["id"], **asdict(policy(Observation(**row["observation"])))}
            for row in request["items"]
        ]
    return reply


class BindingReplayTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.reference = run(42)
        cls.changed = run(42, model="limit0.v1")

    def test_equivalent_rule_commits_actual_canonical_turns(self):
        candidate = run(42, session=Session(exchange=exchange))
        self.assertEqual(candidate.turns, self.reference.turns)
        self.assertEqual(len(candidate.turns), 60)
        self.assertEqual([row["tick"] for row in candidate.records], list(range(1, 61)))
        self.assertEqual(candidate.decision.route, "surface")
        self.assertEqual(candidate.observation.tick, 30)
        self.assertEqual(candidate.observation.slot, 60)

    def test_changed_rule_is_repeatable_and_matches_python(self):
        first = run(42, session=Session(exchange=exchange), model="limit0.v1")
        second = run(42, session=Session(exchange=exchange), model="limit0.v1")
        self.assertEqual(first.turns, second.turns)
        self.assertEqual(first.turns, self.changed.turns)
        self.assertEqual(first.observation, self.reference.observation)
        self.assertEqual(first.decision.route, "freeway")
        self.assertEqual(first.turns[:29], self.reference.turns[:29])
        self.assertNotEqual(first.turns[29:], self.reference.turns[29:])

    def test_observer_receives_actual_event_once_after_commit(self):
        operations = []
        commits = []

        def transport(request):
            operations.append(request["operation"])
            if request["operation"] == "observe":
                self.assertEqual(len(commits), 30)
                event = request["items"][0]["event"]
                self.assertEqual(event["tick"], 30)
                self.assertEqual(event["route"], self.reference.decision.route)
                self.assertEqual(event["reason"], self.reference.decision.reason)
            return exchange(request)

        def committed(engine):
            line = commit_original(engine)
            commits.append(line)
            return line

        commit_original = binding_replay.commit
        with patch.object(binding_replay, "commit", side_effect=committed):
            candidate = run(42, session=Session(exchange=transport), observe=True)
        self.assertEqual(operations, ["decide", "observe"])
        self.assertEqual(candidate.seen, "surface")
        self.assertIsNone(candidate.observer_error)
        self.assertEqual(candidate.turns, self.reference.turns)

    def test_python_decision_can_be_observed_without_external_decide(self):
        operations = []

        def transport(request):
            operations.append(request["operation"])
            return exchange(request)

        candidate = run(
            42, session=Session(exchange=transport), model="python", observe=True
        )
        self.assertEqual(operations, ["observe"])
        self.assertEqual(candidate.turns, self.reference.turns)

    def test_observer_failure_cannot_change_traffic_or_retry(self):
        calls = []

        def transport(request):
            calls.append(request["operation"])
            if request["operation"] == "observe":
                raise WireError("timeout", "observer delivery timed out")
            return exchange(request)

        candidate = run(42, session=Session(exchange=transport), observe=True)
        self.assertEqual(calls, ["decide", "observe"])
        self.assertEqual(candidate.observer_error, "timeout")
        self.assertIsNone(candidate.seen)
        self.assertEqual(candidate.turns, self.reference.turns)

    def test_observer_has_no_engine_references_even_on_unexpected_error(self):
        session = Session(exchange=exchange)

        def broken_observer(observation, decision):
            object.__setattr__(observation, "surface_count", 999)
            object.__setattr__(decision, "route", "freeway")
            raise RuntimeError("untrusted diagnostic text")

        with patch.object(session, "observe", side_effect=broken_observer) as observer:
            candidate = run(42, session=session, observe=True)
        self.assertEqual(observer.call_count, 1)
        self.assertEqual(candidate.observation, self.reference.observation)
        self.assertEqual(candidate.decision, self.reference.decision)
        self.assertEqual(candidate.observer_error, "runtime")
        self.assertEqual(candidate.turns, self.reference.turns)

    def test_required_decision_failure_propagates_without_fallback(self):
        def transport(request):
            raise WireError("missing", "required reply missing")

        with self.assertRaises(WireError) as caught:
            run(42, session=Session(exchange=transport))
        self.assertEqual(caught.exception.code, "missing")

    def test_resume_really_checkpoints_and_restores_before_selected_policy(self):
        for model, expected in (
            ("stock.v1", self.reference),
            ("limit0.v1", self.changed),
        ):
            with self.subTest(model=model):
                session = Session(exchange=exchange)
                previous_generation = session.run
                with (
                    patch.object(
                        binding_replay, "checkpoint", wraps=checkpoint
                    ) as save,
                    patch.object(binding_replay, "restore", wraps=restore) as load,
                ):
                    candidate = run(
                        42, session=session, model=model, resume=True, observe=True
                    )
                self.assertEqual(save.call_count, 1)
                self.assertEqual(load.call_count, 1)
                self.assertEqual(candidate.cut, 29)
                self.assertNotEqual(session.run, previous_generation)
                self.assertEqual(candidate.turns, expected.turns)
                self.assertEqual(candidate.seen, expected.decision.route)

    def test_bad_configuration_is_rejected_before_replay(self):
        with self.assertRaises(ValueError):
            run(42, model="unknown")
        with self.assertRaises(ValueError):
            run(42, observe=True)


if __name__ == "__main__":
    unittest.main()
