"""Conformance checks for the portable VehicleTrip v1 examples."""

import json
import tempfile
import unittest
from copy import deepcopy
from itertools import permutations
from pathlib import Path

from bridge_vehicle_trips import BridgeRoutes, proposal_lines
from day_demand import DemandSample, Request
from native_day_reference import STEPS
from native_demand_reference import reference
from sim_identity import json_bytes
from vehicle_trip_contract import (
    FIXTURE,
    NODE_IDS,
    OPEN_RUN,
    evaluate,
    load,
    verify,
    verify_open_run,
)


class TripTests(unittest.TestCase):
    def setUp(self):
        self.case = load()
        self.school, _, _, self.clinic, *_ = self.case["commands"]

    def test_expected_snapshots_and_first_mismatch(self):
        verify(self.case)
        steps = self.case["steps"]
        steps[1]["expected"][2]["departure_delay"] = 0
        with self.assertRaisesRegex(ValueError, "movement 1"):
            verify(self.case)

    def test_retries_and_order(self):
        commands = self.case["commands"]
        for batch in [commands[::-1], commands[::2] + commands[1::2], commands * 2]:
            verify(self.case | {"commands": batch})
        # Exercise every order of an identical retry mixed with a conflict.
        for batch in permutations([commands[1], commands[1], commands[-1]]):
            outcomes = evaluate(self.case | {"commands": list(batch)})[0]
            self.assertEqual(len(outcomes), 1)
            self.assertEqual(outcomes[0]["reason"], "conflicting_key")

    def test_a_node_id_and_its_name_are_the_same_place(self):
        case = load(NODE_IDS)
        verify(case)
        nodes = case["nodes"]
        names = {node: name for name, node in nodes.items()}
        for form in (nodes, names):
            commands = deepcopy(case["commands"])
            for command in commands:
                for end in ("origin", "destination"):
                    text = command["trip"][end]
                    command["trip"][end] = form.get(text, text)
            verify(case | {"commands": commands})
        oak, elm = nodes["oak.entry"], nodes["elm.entry"]
        for bad in ({"oak.entry": "oak"}, {"no spaces": oak}, {elm: oak}):
            with self.assertRaises(ValueError):
                verify(case | {"nodes": bad})

    def test_open_run_calls_and_snapshots(self):
        verify_open_run(load(OPEN_RUN))
        case = load(OPEN_RUN)
        case["steps"][2]["expected"][2]["status"] = "scheduled"
        with self.assertRaisesRegex(ValueError, "Outcome mismatch at movement 2"):
            verify_open_run(case)
        # Each expected refusal has to happen, and nothing else may be refused.
        for step, calls in enumerate(s["calls"] for s in load(OPEN_RUN)["steps"]):
            for i in range(len(calls)):
                case = load(OPEN_RUN)
                call = case["steps"][step]["calls"][i]
                call["refused"] = not call["refused"]
                with self.assertRaisesRegex(ValueError, "Call mismatch"):
                    verify_open_run(case)

    def test_open_run_arrival_frees_claims_for_the_next_movement(self):
        def moved(to):
            case = load(OPEN_RUN)
            (at,) = [s["at"] for s in case["steps"] if s["arrivals"]]
            arrivals, case["steps"][at]["arrivals"] = case["steps"][at]["arrivals"], []
            if to is not None:
                case["steps"][at + to]["arrivals"] = arrivals
            return case

        # Without a release, or with a late one, the trip back is refused.
        for to in (None, 1):
            with self.assertRaisesRegex(ValueError, "Outcome mismatch at movement 10"):
                verify_open_run(moved(to))
        # An early one lets in the trip that is due while the car still drives.
        with self.assertRaisesRegex(ValueError, "Outcome mismatch at movement 9"):
            verify_open_run(moved(-1))
        # Only a vehicle on a trip can arrive.
        case = load(OPEN_RUN)
        for name in (*case["vehicles"], *case["travelers"]):
            case["steps"][0]["arrivals"] = [name]
            with self.assertRaisesRegex(ValueError, "not on a trip"):
                verify_open_run(case)

    def test_open_run_ignores_order_and_division_between_movements(self):
        def merged(calls):
            accepted = [
                c for call in calls if not call["refused"] for c in call["commands"]
            ]
            return [{"refused": False, "commands": accepted}]

        def split(calls):
            return [
                {"refused": call["refused"], "commands": part}
                for call in calls
                for part in (
                    [call["commands"]]
                    if call["refused"]
                    else [[command] for command in call["commands"]]
                )
            ]

        def backwards(calls):
            return [
                call | {"commands": call["commands"][::-1]} for call in split(calls)
            ][::-1]

        for arrange in (merged, split, backwards):
            case = load(OPEN_RUN)
            for step in case["steps"]:
                step["calls"] = arrange(step["calls"])
            verify_open_run(case)

    def test_waiting_claims_identity_and_earlier_time_beats_key(self):
        early = deepcopy(self.clinic)
        early["key"] = "z"
        early["trip"]["desired_departure_time"] = 0
        self.case["steps"][0]["blocked"] = ["elm.entry"]
        for field, substitute in [("vehicle_id", None), ("traveler_ids", [])]:
            later = deepcopy(self.clinic)
            later["trip"][field] = substitute
            steps = evaluate(self.case | {"commands": [later, early]})
            self.assertEqual([r["status"] for r in steps[0]], ["scheduled", "waiting"])
            self.assertEqual(steps[1][0]["reason"], "identity_conflict")
            self.assertEqual(steps[1][1]["departure_delay"], 1)
            self.assertEqual(steps[1][1]["vehicle_id"], early["trip"]["vehicle_id"])

    def test_vehicle_and_travelers_claimed_together(self):
        first, second, third = (deepcopy(self.clinic) for _ in range(3))
        first["trip"]["traveler_ids"] = []
        second["key"], third["key"] = "b", "c"
        third["trip"]["vehicle_id"] = None
        for batch in permutations([first, second, third]):
            rows = evaluate(self.case | {"commands": list(batch)})[1]
            self.assertEqual(
                [r["status"] for r in rows], ["admitted", "rejected", "waiting"]
            )
            self.assertEqual(rows[1]["reason"], "identity_conflict")

    def test_semantic_rejections(self):
        for field, value, expected in [
            ("destination", "missing", "invalid_destination"),
            ("vehicle_type", "missing", "invalid_vehicle_type"),
            ("vehicle_type", "car", "invalid_vehicle"),
            ("traveler_ids", self.case["travelers"] * 2, "invalid_traveler"),
        ]:
            command = deepcopy(self.clinic)
            command["trip"][field] = value
            self.assertEqual(
                evaluate(self.case | {"commands": [command]})[0][0]["reason"], expected
            )
        for field, empty, expected in [
            ("sources", [], "invalid_source"),
            ("vehicles", {}, "invalid_vehicle"),
            ("travelers", [], "invalid_traveler"),
        ]:
            row = evaluate(self.case | {field: empty, "commands": [self.clinic]})[0][0]
            self.assertEqual(row["reason"], expected)

    def test_shape_and_time_errors_abort_batch(self):
        for change in [{"version": True}, {"version": 2}, {"key": "a b"}, {"seed": 42}]:
            with self.assertRaises(ValueError):
                evaluate(self.case | {"commands": [self.school, self.clinic | change]})
        for change in [
            {"desired_departure_time": t} for t in [False, -1, 0.5, 2**32]
        ] + [
            {"seed": 42},
            {"vehicle_id": self.case["travelers"][0]},
            {"traveler_ids": None},
        ]:
            bad = self.clinic | {"trip": self.clinic["trip"] | change}
            with self.assertRaises(ValueError):
                evaluate(self.case | {"commands": [bad]})
        for step in [{"at": 1, "blocked": []}, {"at": 0, "blocked": ["missing"]}]:
            with self.assertRaises(ValueError):
                evaluate(self.case | {"steps": [step]})

    def test_invalid_json_and_registries(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "example.json"
            for text in ['{"trip":{"key":"a","key":"b"}}', '{"at":-0}']:
                path.write_text(text, encoding="utf-8")
                with self.assertRaises(ValueError):
                    load(path)
        for change in [
            {"seed": 2**53},
            {"steps_per_second": 0},
            {"vehicles": {"van": "car"}},
            {"travelers": ["unknown"]},
            {"sources": ["bad token"]},
        ]:
            with self.assertRaises(ValueError):
                evaluate(self.case | change)

    def test_legacy_view_of_first_westbound_trip(self):
        example = load(FIXTURE.with_name("bridge-v1.json"))
        line = next(reference(example["seed"]))
        self.assertEqual(line, json_bytes(example["legacy"]) + b"\n")
        record = json.loads(line)
        side, slot = record["direction"], record["slot"]
        routes = BridgeRoutes(example["seed"])
        self.assertEqual(example["route"], list(routes.route(side, slot)))
        self.assertEqual(example["steps_per_second"], STEPS)
        committed = next(proposal_lines(example["seed"], committed=True))
        self.assertEqual(committed, json_bytes(example["proposal"]) + b"\n")
        plan = deepcopy(example["proposal"])
        plan["trip"].update(vehicle_id=None, traveler_ids=[])
        self.assertEqual(
            next(proposal_lines(example["seed"])), json_bytes(plan) + b"\n"
        )

    def test_bridge_routes_and_tied_plans(self):
        self.assertIs(Request, DemandSample)
        routes = BridgeRoutes(42)
        west = routes.proposal("west", DemandSample(40067, 28797, False))
        self.assertEqual(west["key"], "west.040067")
        self.assertEqual(west["trip"]["desired_departure_time"], 345564)
        self.assertEqual(west["trip"]["origin"], "west.meter.9")
        self.assertEqual(west["trip"]["destination"], "west.sf.ramp.1")
        self.assertEqual(
            routes.route("east", 9),
            (
                "east.ybi.entry",
                "east.deck.D5.part.3",
                "east.gain.7",
                "east.split.7",
                "east.branch.1",
            ),
        )
        a, b, retry = [
            routes.proposal("east", DemandSample(slot, 10, True)) for slot in (0, 5, 0)
        ]
        self.assertEqual(a, retry)
        self.assertEqual(a["trip"]["vehicle_type"], "truck")
        self.assertEqual(a["trip"], b["trip"])
        self.assertNotEqual(a["key"], b["key"])
        case = self.case | {
            "commands": [a, b, retry],
            "sources": [a["source"]],
            "origins": [a["trip"]["origin"]],
            "destinations": [a["trip"]["destination"]],
            "vehicles": {},
            "steps_per_second": STEPS,
            "vehicle_types": ["truck"],
            "steps": [{"at": i, "blocked": []} for i in range(122)],
        }
        final = evaluate(case)[-1]
        self.assertEqual([row["key"] for row in final], [a["key"], b["key"]])
        self.assertEqual([row["actual_departure_time"] for row in final], [120, 121])
