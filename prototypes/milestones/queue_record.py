"""Pure committed queue snapshot shared by the map and headless clients."""

from collections import Counter
from dataclasses import asdict

from corridor import LENGTHS, on_road
from motion import PROFILES, STEPS, Sample
from run_trace import vehicle_rows


def reading_data(reading):
    """Serialize an immutable reading without copying its mapping proxy."""
    return {
        "tick": reading.tick,
        "substep": reading.substep,
        "roads": {key: asdict(value) for key, value in reading.roads.items()},
        "wait": reading.wait,
        "offmap_wait": reading.offmap_wait,
        "completed": reading.completed,
    }


def tick_snapshot(city, flow, stats, crossed, history, built, earned, event):
    end = flow.frames[-1] if flow.frames else Sample({}, len(city.waiting), ())
    prior = flow.frames[-2] if len(flow.frames) > 1 else end
    vehicles = vehicle_rows(end, city.waiting, previous=prior)
    exits = []
    for trip in event["crossings"]:
        # The final live body before departure determines its exit speed.
        exit_road, before_exit = next(
            sample.bodies[trip["id"]]
            for sample in reversed(flow.frames)
            if trip["id"] in sample.bodies
        )
        front = LENGTHS[exit_road]
        rear = front - PROFILES[trip["kind"]].length
        lateral = getattr(before_exit, "lateral", None)
        exits.append(
            dict(
                trip,
                status="exited",
                road=exit_road,
                front=front,
                rear=rear,
                speed=front - before_exit.front,
                entering_from=before_exit.entering_from,
                front_xy=on_road(exit_road, front, None, lateral),
                rear_xy=on_road(exit_road, rear, None, lateral),
            )
        )
        if lateral is not None:
            exits[-1].update(lane=getattr(before_exit, "lane", None), lateral=lateral)
    by_id = {row["id"]: row for row in vehicles + exits}
    crossed = crossed + Counter(t.kind for t in end.departures)
    return {
        "sample_substep": STEPS,
        "built": sorted(built),
        "route": city.route,
        "ramp": city.ramp,
        "roads": city.roads.links,
        "arrivals": [
            {key: by_id[identity][key] for key in ("id", "slot", "kind", "origin")}
            for identity in event["arrivals"]
        ],
        "exits": exits,
        "vehicles": vehicles,
        "awards": sorted(earned),
        "new_awards": event["awards"],
        "counters": {
            "waiting": len(vehicles),
            "onmap": len(end.bodies),
            "offmap": end.outside,
            "queued": end.queued,
            "current_tick_peak": max(s.queued for s in flow.frames),
            "peak_queue": max(history + [max(s.queued for s in flow.frames)]),
            "crossed_by_kind": {kind: crossed[kind] for kind in PROFILES},
            "waiting_by_kind": {
                kind: sum(v["kind"] == kind for v in vehicles) for kind in PROFILES
            },
        },
        "road_stats": reading_data(stats.current),
    }
