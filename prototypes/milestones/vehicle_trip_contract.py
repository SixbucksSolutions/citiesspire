"""Executable examples for docs/vehicle-trip.md. The road is a test double."""

import json
import re
from pathlib import Path

from sim_identity import entity_id, json_bytes, parse_id

FIXTURE = Path(__file__).parent / "fixtures" / "vehicle-trip" / "v1.json"
OPEN_RUN = FIXTURE.with_name("open-run-v1.json")
NODE_IDS = FIXTURE.with_name("node-ids-v1.json")
type Key = tuple[str, str]


def _unique_fields(pairs: list[tuple[str, object]]) -> dict:
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("Duplicate field")
    return result


def _integer(token: str) -> int:
    if token == "-0":
        raise ValueError("Negative zero")
    return int(token)


def load(path: Path = FIXTURE) -> dict:
    return json.loads(
        path.read_text(encoding="utf-8"),
        object_pairs_hook=_unique_fields,
        parse_int=_integer,
    )


def _token(value: object) -> bool:
    return (
        isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9._-]+", value) is not None
    )


def _is_node_id(text: str) -> bool:
    try:
        parse_id(text, "node")
    except ValueError:
        return False
    return True


def _step(value: object) -> bool:
    return type(value) is int and 0 <= value < 2**32


def _validate(command: dict) -> None:
    if (
        not isinstance(command, dict)
        or command.keys() != {"version", "source", "key", "trip"}
        or type(command["version"]) is not int
        or command["version"] != 1
        or not _token(command["source"])
        or not _token(command["key"])
    ):
        raise ValueError("Invalid v1 submission")
    trip = command["trip"]
    names = {"origin", "destination", "vehicle_type"}
    if (
        not isinstance(trip, dict)
        or trip.keys()
        != names | {"desired_departure_time", "vehicle_id", "traveler_ids"}
        or not all(_token(trip[name]) for name in names)
        or not _step(trip["desired_departure_time"])
        or not isinstance(trip["traveler_ids"], list)
    ):
        raise ValueError("Invalid VehicleTrip")
    if trip["vehicle_id"] is not None:
        parse_id(trip["vehicle_id"], "vehicle")
    for traveler in trip["traveler_ids"]:
        parse_id(traveler, "citizen")


def _place(case: dict, text: str) -> str:
    """Look up a node's name. A name and its node's ID are the same place."""
    return case.get("nodes", {}).get(text, text)


def _places(case: dict, name: str) -> set[str]:
    return {_place(case, text) for text in case[name]}


def _reason(case: dict, source: str, trip: dict) -> str | None:
    if source not in case["sources"]:
        return "invalid_source"
    if trip["origin"] not in _places(case, "origins"):
        return "invalid_origin"
    if trip["destination"] not in _places(case, "destinations"):
        return "invalid_destination"
    if trip["vehicle_type"] not in case["vehicle_types"]:
        return "invalid_vehicle_type"
    vehicle = trip["vehicle_id"]
    if vehicle is not None and case["vehicles"].get(vehicle) != trip["vehicle_type"]:
        return "invalid_vehicle"
    travelers = trip["traveler_ids"]
    if len(set(travelers)) != len(travelers) or set(travelers).difference(
        case["travelers"]
    ):
        return "invalid_traveler"
    return None


def _snapshot(
    key: Key,
    trip: dict,
    now: int,
    reason: str | None,
    vehicle: str | None,
    actual: int | None,
) -> dict:
    desired = trip["desired_departure_time"]
    if reason:
        status = "rejected"
    elif now < desired:
        status = "scheduled"
    else:
        status = "admitted" if actual is not None else "waiting"
    return {
        "version": 1,
        "source": key[0],
        "key": key[1],
        "observed_at": now,
        "status": status,
        "reason": reason,
        "vehicle_id": None if reason else vehicle or trip["vehicle_id"],
        "traveler_ids": [] if reason else trip["traveler_ids"].copy(),
        "actual_departure_time": actual,
        "departure_delay": None if actual is None else actual - desired,
    }


def _validate_context(case: dict) -> None:
    if (
        not _token(case["world"])
        or type(case["seed"]) is not int
        or abs(case["seed"]) >= 2**53
        or not _step(case["steps_per_second"])
        or not case["steps_per_second"]
        or not isinstance(case["vehicles"], dict)
        or not isinstance(case["travelers"], list)
        or not isinstance(case.get("commands", []), list)
        or not isinstance(case["steps"], list)
    ):
        raise ValueError("Invalid simulation context")
    for name in ("sources", "origins", "destinations", "vehicle_types"):
        if not isinstance(case[name], list) or not all(map(_token, case[name])):
            raise ValueError(f"Invalid {name} registry")
    nodes = case.get("nodes", {})
    if not isinstance(nodes, dict) or not all(map(_token, nodes)):
        raise ValueError("Invalid nodes registry")
    for name, node in nodes.items():
        parse_id(node, "node")
        if _is_node_id(name):
            raise ValueError("A node name reads as an ID")
    for vehicle, kind in case["vehicles"].items():
        parse_id(vehicle, "vehicle")
        if kind not in case["vehicle_types"]:
            raise ValueError("Unregistered vehicle type")
    for traveler in case["travelers"]:
        parse_id(traveler, "citizen")


class Admissions:
    """Accept submissions between movements. The caller reports arrivals."""

    def __init__(self, case: dict) -> None:
        _validate_context(case)
        self.case = case
        self.now = 0
        self.trips: dict[Key, dict] = {}
        self.settled: set[Key] = set()
        self.rejected: dict[Key, str] = {}
        self.assigned: dict[Key, str] = {}
        self.claimed: dict[str, Key] = {}
        self.admitted: dict[Key, int] = {}

    def submit(self, commands: list[dict]) -> None:
        """Take one call whole, or raise ValueError and change nothing."""
        for command in commands:
            _validate(command)
        commands = [self._resolved(command) for command in commands]
        for command in commands:
            key, trip = (command["source"], command["key"]), command["trip"]
            if key in self.settled:
                # A conflict stays rejected whichever version is retried.
                conflict = self.rejected.get(key) == "conflicting_key"
                if not conflict and self.trips[key] != trip:
                    raise ValueError(f"{key} was submitted with different details")
            elif trip["desired_departure_time"] < self.now:
                raise ValueError(f"{key} asks to depart before movement {self.now}")
        for command in commands:
            key, trip = (command["source"], command["key"]), command["trip"]
            if key in self.settled:
                continue
            if self.trips.setdefault(key, trip) != trip:
                self.rejected[key] = "conflicting_key"
            elif reason := _reason(self.case, key[0], trip):
                self.rejected.setdefault(key, reason)

    def _resolved(self, command: dict) -> dict:
        trip = command["trip"]
        ends = {
            name: _place(self.case, trip[name]) for name in ("origin", "destination")
        }
        return command | {"trip": trip | ends}

    def advance(self, blocked: list[str]) -> list[dict]:
        if not isinstance(blocked, list) or not all(map(_token, blocked)):
            raise ValueError("Invalid blocked origins")
        unavailable = {_place(self.case, origin) for origin in blocked}
        if unavailable.difference(_places(self.case, "origins")):
            raise ValueError("Unknown blocked origin")
        now, self.now = self.now, self.now + 1
        self.settled.update(self.trips)

        def priority(key: Key):
            return self.trips[key]["desired_departure_time"], key

        for key in sorted(self.trips, key=priority):
            trip = self.trips[key]
            if trip["desired_departure_time"] > now:
                break
            if key in self.rejected or key in self.admitted:
                continue
            if key not in self.assigned:
                vehicle = trip["vehicle_id"] or entity_id(
                    self.case["seed"],
                    "vehicle",
                    ("vehicle-trip-v1", *key),
                    world=self.case["world"],
                )
                people = trip["traveler_ids"]
                if (
                    vehicle in self.claimed
                    or not self.claimed.keys().isdisjoint(people)
                    or (trip["vehicle_id"] is None and vehicle in self.case["vehicles"])
                ):
                    self.rejected[key] = "identity_conflict"
                    continue
                self.assigned[key] = vehicle
                self.claimed.update(dict.fromkeys([vehicle, *people], key))
            if trip["origin"] not in unavailable:
                self.admitted[key] = now
                unavailable.add(trip["origin"])
        return [
            _snapshot(
                key,
                self.trips[key],
                now,
                self.rejected.get(key),
                self.assigned.get(key),
                self.admitted.get(key),
            )
            for key in sorted(self.trips)
        ]

    def release(self, vehicle: str) -> None:
        """End the trip of a vehicle that arrived in the latest movement."""
        key = self.claimed.get(vehicle)
        if key not in self.admitted or self.assigned[key] != vehicle:
            raise ValueError(f"{vehicle} is not on a trip")
        for claim in (vehicle, *self.trips[key]["traveler_ids"]):
            del self.claimed[claim]


def _steps(case: dict) -> list[dict]:
    for now, step in enumerate(case["steps"]):
        if not _step(step["at"]) or now != step["at"]:
            raise ValueError("Expected consecutive movement indices from zero")
    return case["steps"]


def evaluate(case: dict) -> list[list[dict]]:
    """Read one closed batch. Expected outcomes never feed admission."""
    batch = Admissions(case)
    batch.submit(case["commands"])
    return [batch.advance(step["blocked"]) for step in _steps(case)]


def _compare(step: dict, actual: list[dict]) -> None:
    if json_bytes(step["expected"]) != json_bytes(actual):
        raise ValueError(f"Outcome mismatch at movement {step['at']}: {actual}")


def verify(case: dict) -> None:
    for step, actual in zip(case["steps"], evaluate(case), strict=True):
        _compare(step, actual)


def verify_open_run(case: dict) -> None:
    """Make every call before its movement, then compare the snapshots."""
    run = Admissions(case)
    for step in _steps(case):
        for call in step["calls"]:
            try:
                run.submit(call["commands"])
                refused = False
            except ValueError:
                refused = True
            if refused != call["refused"]:
                raise ValueError(f"Call mismatch at movement {step['at']}: {call}")
        _compare(step, run.advance(step["blocked"]))
        for vehicle in step["arrivals"]:
            run.release(vehicle)


if __name__ == "__main__":
    example = load()
    verify(example)
    print("Step  Source/key  Outcome    Actual  Delay  Reason")
    for step in example["steps"]:
        for row in step["expected"]:
            name = f"{row['source']}/{row['key']}"
            actual = json.dumps(row["actual_departure_time"])
            delay = json.dumps(row["departure_delay"])
            print(
                f"{step['at']:>4}  {name:<10}  {row['status']:<9}  "
                f"{actual:>6}  {delay:>5}  {row['reason'] or ''}".rstrip()
            )
    verify(load(NODE_IDS))
    print("Node IDs: a name and its node's ID gave the same outcomes.")
    open_run = load(OPEN_RUN)
    verify_open_run(open_run)
    print(f"Open run: all {len(open_run['steps'])} movements matched.")
