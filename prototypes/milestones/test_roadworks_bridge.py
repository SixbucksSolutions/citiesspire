"""Finite bridge pressure and closure regressions."""

import itertools
import unittest

import demand_study
from roadworks_bridge import CLOSE, REOPEN, SPACE, STEPS, Bridge


def requests(seed=17):
    return demand_study.generate(seed, demand_study.sites(seed, "base"))


class BridgeTests(unittest.TestCase):
    def test_pressure_conservation_spacing_and_drain(self):
        trips = requests()
        bridge = Bridge(17, trips, True)
        sent = set()
        blocked = 0
        for tick in range(1, 401):
            credits = {"out": 0, "in": 0} if tick < 120 else {"out": 2, "in": 2}
            result = bridge.advance(tick, credits)
            for direction, capacity in credits.items():
                self.assertLessEqual(
                    sum(t["direction"] == direction for t in result["transfers"]),
                    capacity,
                )
            active = {v["id"] for v in result["vehicles"]}
            transferred = {v["id"] for v in result["transfers"]}
            self.assertFalse(sent & transferred)
            self.assertFalse(active & (sent | transferred))
            sent |= transferred
            arrived = {t["id"] for t in trips if t["arrival"] <= tick}
            self.assertEqual(active | sent, arrived)
            for key in bridge.keys:
                deck = [bridge.states[i] for i in bridge.deck[key]]
                for leader, follower in itertools.pairwise(deck):
                    self.assertGreaterEqual(
                        leader["progress"] - follower["progress"] + 1e-10,
                        SPACE[leader["kind"]],
                    )
            self.assertGreaterEqual(result["blocked_steps"], blocked)
            blocked = result["blocked_steps"]
        self.assertGreater(blocked, 0)
        self.assertEqual(len(sent), len(trips))

    def test_closure_identity_and_replay(self):
        trips = requests()
        streams = [Bridge(17, trips, True), Bridge(17, trips, True)]
        events = []
        for tick in range(1, 201):
            a, b = [bridge.advance(tick, {"out": 1, "in": 1}) for bridge in streams]
            self.assertEqual(a, b)
            events.extend(a["events"])
            for vehicle in a["vehicles"] + a["transfers"]:
                original = next(t for t in trips if t["id"] == vehicle["id"])
                for field in original:
                    self.assertEqual(vehicle[field], original[field])
        for event in events:
            if (
                event["event"] == "deck entered"
                and event["route"] == "bay"
                and event["lane"] == 2
            ):
                state = streams[0].states[event["id"]]
                self.assertFalse(
                    state["direction"] == "out"
                    and CLOSE * STEPS <= event["step"] < REOPEN * STEPS
                )
        self.assertTrue(any(e["event"] == "lane closed" for e in events))
        self.assertTrue(any(e["event"] == "lane reopened" for e in events))

    def test_tick_and_credit_validation(self):
        bridge = Bridge(17, requests(), False)
        with self.assertRaises(ValueError):
            bridge.advance(2, {"out": 1, "in": 1})
        with self.assertRaises(ValueError):
            bridge.advance(1, {"out": -1, "in": 1})


if __name__ == "__main__":
    unittest.main()
