"""Integer-only inputs for the accepted synthetic merge and lane-policy models.

Fixed fields declare the v1 engine configuration and are checked before execution;
only the stated intervention is variable. These are uncalibrated map units.
"""

from copy import deepcopy

import choice_flow as choice
import east_flow as east
from choice_study import Study as ChoiceStudy
from east_study import Study as EastStudy
from fixture_format import require_shape


def _editable(case):
    if case == "merge":
        return ("inputs", "requests", 2, "lane")
    if case == "lane_choice":
        return ("inputs", "requests", 0, "profile", "threshold")
    raise ValueError("Unknown motion fixture")


def make(case: str, seed: int) -> dict:
    """Expand the complete authored trip manifest, independent of simulation results."""
    _editable(case)
    if type(seed) is not int or seed != 42:
        raise ValueError("Motion v1 fixtures support seed 42 only")
    merge = case == "merge"
    requests = east.demand(seed) if merge else choice.demand(seed)
    world = "east_crossing" if merge else "lane_lab"
    if merge:
        paths = east.layout(seed)
        # GAP is an exact integral binary64 constant in the legacy model.
        paths["gap"] = int(paths["gap"])
    else:
        paths = {
            "length": choice.LENGTH,
            "merge_end": choice.MERGE_END,
            "exit": choice.EXIT,
            "lanes": {str(k): v for k, v in choice.LANES.items()},
            "movements": {
                "required": [[3, 2]],
                "optional_through_only": [[1, 2], [2, 1]],
                "exit_completion_lane": 2,
                "exit_gate": choice.EXIT,
                "through_gate": choice.LENGTH,
                "optional_end_rule": "front + change_distance + body_length < exit_gate",
                "lane3_end": choice.MERGE_END,
            },
        }
    return {
        "units": {
            "distance": "uncalibrated map units; vehicle front coordinates",
            "time": "substeps; 12 substeps per tick",
            "decimal": "coefficient times 10 to exponent; exact decimal input converted to binary64",
            "numeric_dimensions": {
                "gap_change_distance_lengths_empty_room_initial_x": "map units",
                "car_speed_truck_speed_initial_speed_braking_delta_stop_epsilon": "map units per substep",
                "brake_accel": "map units per substep squared",
                "max_steps_initial_last_change": "substeps",
                "lane_indices_and_profile_mixed": "dimensionless",
            },
            "decimal_rounding": "nearest IEEE-754 binary64, ties to even; no prior decimal rounding",
            "integer_range": [-(2**53 - 1), 2**53 - 1],
            "output_rounding": "legacy binary64, position and speed rounded to 7 decimal places",
            "profile": "patience and cooldown in substeps; threshold in predicted saved substeps",
        },
        "creation": {
            "world": world,
            "algorithm": "entity-v1; sim_identity.entity_id",
            "identity_input": ["entity-v1", world, seed, "vehicle", "integer slot key"],
            "identity_encoding": "UTF-8 canonical JSON; sorted object keys, compact separators; BLAKE2s digest_size=16; UUID version=4; kind_ prefix",
            "path_identity": "merge layout exposes engine segment/lane IDs; lane_choice uses lane numbers and scalar gates, no road/segment entity IDs",
            "vehicles": [
                {
                    "kind": "vehicle",
                    "key": r["slot"],
                    "id": r["id"],
                    "created_tick": r["created_tick"],
                    "created_substep": r["created_substep"],
                }
                for r in requests
            ],
            "path_keys": "merge segments use name; lanes use [segment name, lane]; created at tick/substep 0",
        },
        "paths": paths,
        "order": [
            "issue arrivals in manifest order; admit pending trips in order when safe",
            "reserve lane changes front first then stable slot",
            "integrate movement front first then stable slot",
            "complete at gate; snapshot stable slot order; drain all demand",
        ],
        "inputs": {
            "model": "accepted-lane-lab",
            "version": 1,
            "steps_per_tick": choice.STEPS,
            "policies": ["required"] if merge else list(choice.MODES),
            "requests": requests,
            "route_eligibility": {"through": [1, 2, 3], "exit": [2, 3]},
            "required_change": {"source": 3, "target": 2, "start": 55},
            "optional_change": {"source_targets": [[1, 2], [2, 1]], "room_gain": 20},
            "motion": {
                "gap": {"coefficient": 7, "exponent": 0},
                "change_distance": {"coefficient": 72, "exponent": 0},
                "brake": {"coefficient": 32, "exponent": -2},
                "accel": {"coefficient": 12, "exponent": -2},
                "car_speed": {"coefficient": 35, "exponent": -1},
                "truck_speed": {"coefficient": 18, "exponent": -1},
                "car_length": 14,
                "truck_length": 24,
                "empty_room": 10000,
                "initial_speed": 0,
                "initial_x": 0,
                "initial_last_change": -1000,
                "braking_delta": {"coefficient": 25, "exponent": -3},
                "stop_epsilon": {"coefficient": 1, "exponent": -9},
                "lateral_curve": "f*f*(3-2*f); distance budget divided by hypot(1,slope)",
                "max_steps": 2401 if merge else 1201,
                "rear_exit": merge,
                "record_yields": merge,
            },
        },
    }


def validate(case: str, seed: int, body: dict) -> None:
    value = require_shape(body, make(case, seed), _editable(case))
    if case == "merge":
        if value not in (1, 2):
            raise ValueError("Nonprobe merge lane must be 1 or 2")
    elif not 0 <= value <= 10000:
        raise ValueError("Threshold outside supported range")


def run(case: str, seed: int, body: dict):
    """Execute loaded trips, never expected records, through the original engine."""
    validate(case, seed, body)
    requests = deepcopy(body["inputs"]["requests"])
    study = (
        EastStudy(seed, requests=requests)
        if case == "merge"
        else ChoiceStudy(seed, requests=requests)
    )
    yield from study.turns()


def change(case: str, body: dict) -> None:
    path = _editable(case)
    current = body
    for key in path[:-1]:
        current = current[key]
    current[path[-1]] = 2 if case == "merge" else 10000
