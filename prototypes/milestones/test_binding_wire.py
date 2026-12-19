"""Atomic host validation, explicit retry correlation and bounded process I/O."""

import copy
import sys
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

import binding_wire as wire
from binding_stdio import StdioTransport
from detour import Observation, stock
from sim_identity import entity_id, parse_id, vehicle_id


def sample(slot=60):
    return Observation(vehicle_id(42, slot), slot, 30, 20, True, 2, 4)


def response(request):
    reply = copy.deepcopy(request)
    reply["items"] = []
    for item in reversed(request["items"]):
        if request["operation"] == "decide":
            decision = stock(Observation(**item["observation"]))
            reply["items"].append(
                {"id": item["id"], "route": decision.route, "reason": decision.reason}
            )
        else:
            reply["items"].append({"id": item["id"], "seen": item["event"]["route"]})
    return reply


class WireTests(unittest.TestCase):
    def assert_code(self, code, action):
        with self.assertRaises(wire.WireError) as caught:
            action()
        self.assertEqual(caught.exception.code, code)
        self.assertTrue(str(caught.exception))

    def test_reversed_batch_is_committed_in_request_order(self):
        observations = [sample(slot) for slot in range(50)]
        observations[3] = replace(observations[3], report_tick=31)
        session = wire.Session(response)
        self.assertEqual(session.decide(observations), list(map(stock, observations)))
        self.assertEqual(parse_id(session.run, "run").version, 7)
        self.assertEqual(session.decide([]), [])

    def test_request_id_ignores_generation_and_nonidentity_fields(self):
        original = sample()
        self.assertEqual(
            wire.request_id(original),
            wire.request_id(replace(original, slot=9, surface_count=400)),
        )
        self.assertNotEqual(
            wire.request_id(original), wire.request_id(replace(original, tick=31))
        )

    def test_v2_identity_types_and_preserved_fork_uuid(self):
        observation = sample()
        self.assertEqual(
            observation.vehicle_id, "vehicle_19ac3f1d-591a-4755-9bed-2ad6489c3a9e"
        )
        self.assertEqual(
            wire.request_id(observation),
            "decision_097217b3-99fc-482a-9cee-5ab92b12f5bf",
        )
        self.assertEqual(wire.SCHEMA, "citiesspire.detour.v2")
        raw_vehicle = observation.vehicle_id.removeprefix("vehicle_")
        for value in (
            raw_vehicle,
            "decision_" + raw_vehicle,
            "vehicle_" + raw_vehicle.upper(),
            "vehicle_019b0000-0000-7000-8000-000000000001",
        ):
            with self.subTest(value=value):
                self.assert_code(
                    "invalid",
                    lambda value=value: wire.Session(response).decide(
                        [replace(observation, vehicle_id=value)]
                    ),
                )

    def test_replies_reject_legacy_and_wrong_identity_types(self):
        for field, value in (
            ("schema", "citiesspire.detour.v1"),
            ("run", "019b0000-0000-7000-8000-000000000001"),
            ("run", "vehicle_019b0000-0000-7000-8000-000000000001"),
            ("run", "run_19ac3f1d-591a-4755-9bed-2ad6489c3a9e"),
            ("id", "097217b3-99fc-482a-9cee-5ab92b12f5bf"),
            ("id", "vehicle_097217b3-99fc-482a-9cee-5ab92b12f5bf"),
            ("id", "decision_019b0000-0000-7000-8000-000000000001"),
        ):
            with self.subTest(field=field, value=value):

                def exchange(request, field=field, value=value):
                    reply = response(request)
                    target = reply["items"][0] if field == "id" else reply
                    target[field] = value
                    return reply

                self.assert_code(
                    "invalid", lambda: wire.Session(exchange).decide([sample()])
                )

    def test_identical_duplicates_are_idempotent(self):
        def exchange(request):
            reply = response(request)
            reply["items"].append(copy.deepcopy(reply["items"][0]))
            return reply

        self.assertEqual(wire.Session(exchange).decide([sample()]), [stock(sample())])
        self.assertEqual(
            wire.Session(exchange).observe(sample(), stock(sample())), "surface"
        )

    def test_atomic_bad_item_and_retry(self):
        attempts = []

        def exchange(request):
            attempts.append(request["batch"])
            reply = response(request)
            if len(attempts) == 1:
                reply["items"][-1]["route"] = "invalid"
            return reply

        session = wire.Session(exchange)
        observations = [sample(1), sample(2)]
        self.assert_code("invalid", lambda: session.decide(observations))
        self.assertEqual(session.decide(observations), list(map(stock, observations)))
        self.assertEqual(attempts, [1, 2])

    def test_replies_reject_missing_unknown_conflict_and_extras(self):
        def missing(reply):
            reply["items"].clear()

        def unknown(reply):
            reply["items"][0]["id"] = entity_id(1, "fork", 8)

        def conflict(reply):
            duplicate = copy.deepcopy(reply["items"][0])
            duplicate["reason"] = "conflicting reason"
            reply["items"].append(duplicate)

        def extra(reply):
            reply["items"][0]["extra"] = 1

        for code, mutate in [
            ("missing", missing),
            ("unknown", unknown),
            ("conflict", conflict),
            ("invalid", extra),
        ]:
            with self.subTest(code=code):

                def exchange(request, mutate=mutate):
                    reply = response(request)
                    mutate(reply)
                    return reply

                self.assert_code(
                    code, lambda: wire.Session(exchange).decide([sample()])
                )

    def test_restart_rejects_old_run_and_resets_batch(self):
        requests = []

        def exchange(request):
            requests.append(copy.deepcopy(request))
            return response(requests[0])

        session = wire.Session(exchange)
        session.decide([sample()])
        first_run = session.run
        self.assert_code("stale", lambda: session.decide([sample()]))
        session.restart()
        self.assertNotEqual(first_run, session.run)
        self.assert_code("stale", lambda: session.decide([sample()]))
        self.assertEqual([item["batch"] for item in requests], [1, 2, 1])

    def test_transport_cannot_mutate_host_correlation(self):
        def exchange(request):
            request["batch"] += 1
            return response(request)

        self.assert_code("stale", lambda: wire.Session(exchange).decide([sample()]))

    def test_invalid_observations_and_attempt_counters(self):
        invalid = [
            replace(sample(), vehicle_id=sample().vehicle_id.upper()),
            replace(sample(), tick=0),
            replace(sample(), slot=-1),
            replace(sample(), report_tick=-1),
            replace(sample(), surface_count=2**31),
            replace(sample(), known_blocked=1),
            replace(sample(), freeway_count=True),
            replace(sample(), tick=1.0),
            replace(sample(), city_feed={}),
        ]
        requests = []

        def exchange(request):
            requests.append(request)
            return response(request)

        session = wire.Session(exchange)
        for observation in invalid:
            self.assert_code(
                "invalid", lambda observation=observation: session.decide([observation])
            )
        self.assert_code("invalid", lambda: session.decide([sample(), sample()]))
        self.assert_code("invalid", lambda: session.decide([sample()] * 4097))
        self.assert_code("invalid", lambda: session.decide([sample()], model="other"))
        session.decide([sample()])
        self.assertEqual(requests[0]["batch"], len(invalid) + 4)

    def test_invalid_envelope_types_and_values(self):
        changes = {
            "schema": "future",
            "run": "not uuid",
            "batch": True,
            "operation": [],
            "model": {},
            "items": {},
            "extra": 1,
        }
        for field, value in changes.items():
            with self.subTest(field=field):

                def exchange(request, field=field, value=value):
                    reply = response(request)
                    reply[field] = value
                    return reply

                self.assert_code(
                    "invalid", lambda: wire.Session(exchange).decide([sample()])
                )

    def test_malformed_objects_are_diagnostics_without_transport_calls(self):
        cyclic = {}
        cyclic["self"] = cyclic
        for observations in (None, {}, [None], [replace(sample(), city_feed=cyclic)]):
            with self.subTest(observations=observations):
                session = wire.Session(
                    lambda request: self.fail("invalid request sent")
                )
                self.assert_code(
                    "invalid",
                    lambda observations=observations, session=session: session.decide(
                        observations  # pyright: ignore[reportArgumentType] - malformed inputs exercise runtime validation
                    ),
                )
        for reply in (None, [], {}, {"schema": wire.SCHEMA}):
            with self.subTest(reply=reply):
                self.assert_code(
                    "invalid",
                    lambda reply=reply: wire.Session(lambda request: reply).decide(  # pyright: ignore[reportArgumentType] - malformed transport replies exercise runtime validation
                        [sample()]
                    ),
                )

    def test_bad_routes_reasons_and_observer_write(self):
        for field, value in [
            ("route", []),
            ("reason", ""),
            ("reason", " "),
            ("reason", "x" * 161),
            ("reason", "caf\u00e9"),
            ("reason", "line\n"),
        ]:
            with self.subTest(field=field, value=value):

                def exchange(request, field=field, value=value):
                    reply = response(request)
                    reply["items"][0][field] = value
                    return reply

                self.assert_code(
                    "invalid", lambda: wire.Session(exchange).decide([sample()])
                )

        def write_back(request):
            reply = response(request)
            reply["items"][0]["route"] = "freeway"
            return reply

        self.assert_code(
            "invalid",
            lambda: wire.Session(write_back).observe(sample(), stock(sample())),
        )

        def wrong_echo(request):
            reply = response(request)
            reply["items"][0]["seen"] = "freeway"
            return reply

        self.assert_code(
            "invalid",
            lambda: wire.Session(wrong_echo).observe(sample(), stock(sample())),
        )

    def test_transport_exception_has_stable_diagnostic(self):
        for error, code in [
            (TimeoutError("sensitive"), "timeout"),
            (RuntimeError("sensitive"), "runtime"),
        ]:

            def exchange(request, error=error):
                raise error

            with self.assertRaises(wire.WireError) as caught:
                wire.Session(exchange).decide([sample()])
            self.assertEqual(caught.exception.code, code)
            self.assertNotIn("sensitive", str(caught.exception))

    def test_json_byte_boundary(self):
        bad = [b'{"a":1,"a":2}', b'{"a":{"b":1,"b":2}}', b"{} {}", b"\xff", b"[]", b""]
        for data in bad:
            with self.subTest(data=data):
                self.assert_code("invalid", lambda data=data: wire._decode(data))
        self.assertEqual(wire._decode(b"{}\n"), {})
        self.assert_code("invalid", lambda: wire._decode(b" " * (wire.MAX_BYTES + 1)))
        self.assert_code("invalid", lambda: wire._encode({"x": "x" * wire.MAX_BYTES}))

    def run_child(self, source, timeout=5.0):
        # Exercise actual bounded pipe handling with a controlled trusted peer.
        request = {
            "schema": wire.SCHEMA,
            "run": wire.Session().run,
            "batch": 1,
            "operation": "decide",
            "model": "stock.v1",
            "items": [],
        }
        with tempfile.TemporaryDirectory() as directory:
            peer = Path(directory) / "trusted_peer.py"
            peer.write_text(source, encoding="utf-8")
            return StdioTransport(sys.executable, peer, timeout=timeout)(request)

    def test_injected_python_stdio_peer_without_node(self):
        source = """import json, sys
request = json.load(sys.stdin)
request["items"] = [{"id": item["id"], "route": "surface",
                      "reason": "timely blockage report"}
                    for item in reversed(request["items"])]
json.dump(request, sys.stdout)
"""
        with tempfile.TemporaryDirectory() as directory:
            peer = Path(directory) / "trusted_peer.py"
            peer.write_text(source, encoding="utf-8")
            transport = StdioTransport(sys.executable, peer)
            session = wire.Session(exchange=transport)
            observations = [sample(2), sample(1)]
            self.assertEqual(
                session.decide(observations), list(map(stock, observations))
            )
            self.assertTrue(Path(transport.executable).is_absolute())
            self.assertEqual(transport.peer, str(peer.resolve()))

    def test_real_pipes_json_exit_timeout_and_overflow(self):
        self.assertEqual(
            self.run_child("import sys; sys.stdin.buffer.read(); print('{}')"), {}
        )
        self.assert_code("invalid", lambda: self.run_child('print(\'{"a":1,"a":2}\')'))
        self.assert_code("runtime", lambda: self.run_child("raise SystemExit(2)"))
        self.assert_code(
            "timeout", lambda: self.run_child("import time; time.sleep(10)", 0.1)
        )
        self.assert_code(
            "invalid",
            lambda: self.run_child("import sys; sys.stdout.write('x' * 5000000)"),
        )
        self.assert_code(
            "invalid",
            lambda: self.run_child("import sys; sys.stderr.write('x' * 90000)"),
        )


if __name__ == "__main__":
    unittest.main()
