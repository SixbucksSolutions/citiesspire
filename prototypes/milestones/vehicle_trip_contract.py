"""Executable examples for docs/vehicle-trip.md. The road is a test double."""

import json
import re
from pathlib import Path

from sim_identity import entity_id, json_bytes, parse_id

FIXTURE = Path(__file__).parent / "fixtures" / "vehicle-trip" / "v1.json"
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


def _reason(case: dict, source: str, trip: dict) -> str | None:
    if source not in case["sources"]:
        return "invalid_source"
    if trip["origin"] not in case["origins"]:
        return "invalid_origin"
    if trip["destination"] not in case["destinations"]:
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
        or not isinstance(case["commands"], list)
        or not isinstance(case["steps"], list)
    ):
        raise ValueError("Invalid simulation context")
    for name in ("sources", "origins", "destinations", "vehicle_types"):
        if not isinstance(case[name], list) or not all(map(_token, case[name])):
            raise ValueError(f"Invalid {name} registry")
    for vehicle, kind in case["vehicles"].items():
        parse_id(vehicle, "vehicle")
        if kind not in case["vehicle_types"]:
            raise ValueError("Unregistered vehicle type")
    for traveler in case["travelers"]:
        parse_id(traveler, "citizen")


def evaluate(case: dict) -> list[list[dict]]:
    """Read one closed batch. Expected outcomes never feed admission."""
    _validate_context(case)
    trips: dict[Key, dict] = {}
    rejected: dict[Key, str] = {}
    for command in case["commands"]:
        _validate(command)
        key = command["source"], command["key"]
        trip = command["trip"]
        if trips.setdefault(key, trip) != trip:
            rejected[key] = "conflicting_key"
        elif reason := _reason(case, key[0], trip):
            rejected.setdefault(key, reason)

    def priority(key: Key):
        return trips[key]["desired_departure_time"], key

    ordered = sorted(trips, key=priority)
    assigned: dict[Key, str] = {}
    claimed: set[str] = set()
    admitted: dict[Key, int] = {}
    snapshots = []
    for now, step in enumerate(case["steps"]):
        if not _step(step["at"]) or now != step["at"]:
            raise ValueError("Expected consecutive movement indices from zero")
        if not isinstance(step["blocked"], list) or not all(
            map(_token, step["blocked"])
        ):
            raise ValueError("Invalid blocked origins")
        unavailable = set(step["blocked"])
        if unavailable.difference(case["origins"]):
            raise ValueError("Unknown blocked origin")
        for key in ordered:
            trip = trips[key]
            if trip["desired_departure_time"] > now:
                break
            if key in rejected or key in admitted:
                continue
            if key not in assigned:
                vehicle = trip["vehicle_id"] or entity_id(
                    case["seed"],
                    "vehicle",
                    ("vehicle-trip-v1", *key),
                    world=case["world"],
                )
                people = trip["traveler_ids"]
                if (
                    vehicle in claimed
                    or not claimed.isdisjoint(people)
                    or (trip["vehicle_id"] is None and vehicle in case["vehicles"])
                ):
                    rejected[key] = "identity_conflict"
                    continue
                assigned[key] = vehicle
                claimed.update([vehicle, *people])
            if trip["origin"] not in unavailable:
                admitted[key] = now
                unavailable.add(trip["origin"])
        snapshots.append(
            [
                _snapshot(
                    key,
                    trips[key],
                    now,
                    rejected.get(key),
                    assigned.get(key),
                    admitted.get(key),
                )
                for key in sorted(trips)
            ]
        )
    return snapshots


def verify(case: dict) -> None:
    for step, actual in zip(case["steps"], evaluate(case), strict=True):
        if json_bytes(step["expected"]) != json_bytes(actual):
            raise ValueError(f"Outcome mismatch at movement {step['at']}: {actual}")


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
