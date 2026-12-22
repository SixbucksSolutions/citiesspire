"""Stream Bay Bridge VehicleTrip v1 plans or the legacy committed identity view."""

import argparse
import sys
from collections.abc import Iterator
from typing import TypedDict

from coverage_network import Corridor
from day_demand import DIRECTIONS, WORLD, DemandSample
from native_day_reference import STEPS, _route
from native_demand_reference import legacy_record, ordered_samples
from sim_identity import json_bytes


class VehicleTrip(TypedDict):
    origin: str
    destination: str
    vehicle_type: str
    desired_departure_time: int
    vehicle_id: str | None
    traveler_ids: list[str]


class TripProposal(TypedDict):
    version: int
    source: str
    key: str
    trip: VehicleTrip


class BridgeRoutes:
    """Select the original slot-routes-v1 path separately from the plan."""

    def __init__(self, seed: int):
        graph = Corridor(seed)
        self.paths = {
            side: [p for p in graph.paths if p[0].startswith(side + ".")]
            for side in DIRECTIONS
        }

    def route(self, side: str, slot: int) -> tuple[str, ...]:
        return self.paths[side][_route(side, slot)]

    def proposal(self, side: str, sample: DemandSample) -> TripProposal:
        path = self.route(side, sample.slot)
        return TripProposal(
            version=1,
            source=WORLD + "-v1",
            key=f"{side}.{sample.slot:06d}",
            trip=VehicleTrip(
                origin=path[0],
                destination=path[-1],
                vehicle_type="truck" if sample.truck else "car",
                desired_departure_time=sample.second * STEPS,
                vehicle_id=None,
                traveler_ids=[],
            ),
        )


def proposal_lines(seed: int, *, committed: bool = False) -> Iterator[bytes]:
    """The committed view adds legacy identity references without implying admission."""
    samples = ordered_samples(seed)
    routes = BridgeRoutes(seed)
    for side, sample in samples:
        proposal = routes.proposal(side, sample)
        if committed:
            record = legacy_record(seed, side, sample)
            proposal["trip"]["vehicle_id"] = record["vehicle"]["id"]
            proposal["trip"]["traveler_ids"] = [record["driver"]["id"]]
        yield json_bytes(proposal) + b"\n"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument(
        "--committed", action="store_true", help="include legacy vehicle and driver IDs"
    )
    args = parser.parse_args()
    sys.stdout.buffer.writelines(proposal_lines(args.seed, committed=args.committed))
