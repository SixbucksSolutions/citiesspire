"""Lane controls adapter for the shared fixed-step regional engine.

Spillback is ticks with a contiguous stationary queue from the stop line
past a detector 45 px upstream. Yields counts vehicle-ticks deferred by priority;
stops counts vehicles fulfilling a stop, missed counts late wrong destinations.
Completed counts physical departures; successful excludes wrong destinations.
"""

import first_flow
from turn import vehicle_id


def demand(seed):
    """The accepted 24 trips plus a car and truck for each cross-arm movement."""
    trips = first_flow.demand(seed, two_way=True)
    for offset, (route, origin, destination) in enumerate(
        (("us101_i280", "us101", "i280"), ("i280_us101", "i280", "us101"))
    ):
        for kind in ("car", "truck"):
            slot = len(trips)
            trips.append(
                {
                    "slot": slot,
                    "id": vehicle_id(seed, slot),
                    "route": route,
                    "origin": origin,
                    "destination": destination,
                    "direction": "cross",
                    "kind": kind,
                    "arrival": 12 + offset * 4 + (kind == "truck") * 2,
                }
            )
    return trips


def iter_frames(
    seed,
    rules,
    hub,
    *,
    blocked=False,
    late=False,
    trips=None,
    incoming=None,
    signal=None,
    ticks=first_flow.TICKS,
    tick_snapshots=False,
    measure=False,
    reserve_exit=None,
):
    """Run identical requested demand against explicit lane connections."""
    errors = rules.errors()
    if errors:
        raise ValueError("Invalid lane controls: " + "; ".join(map(str, errors)))
    trips = demand(seed) if trips is None else trips
    routes = {}
    counts = {}
    for trip in trips:
        desired = trip["route"]
        lanes = [lane for lane in (1, 2) if rules.exit_lane(desired, lane)]
        if not lanes:
            trip["_path"] = (desired, 0)
            continue
        count = counts.get(desired, 0)
        counts[desired] = count + 1
        lane = lanes[count % len(lanes)]
        actual = desired
        trip["requested_route"] = desired
        trip["requested_destination"] = trip["destination"]
        if trip["slot"] == 3:
            fallback = [n for n in (1, 2) if rules.exit_lane("to_us101", n)]
            if fallback:
                trip["_stage_front"] = (
                    rules.paths("to_us101", fallback[0], hub)[0].length - 120
                )
        if late and trip["slot"] == 3:
            fallback = [n for n in (1, 2) if rules.exit_lane("to_us101", n)]
            if fallback:
                lane = fallback[0]
                actual = "to_us101"
                trip["destination"] = "us101"
                if rules.exit_lane(desired, lane):
                    routes[(desired, lane)] = tuple(
                        p.length for p in rules.paths(desired, lane, hub)
                    )
            trip["_late"] = True
        if not late and trip["slot"] == 3:
            fallback = [n for n in (1, 2) if rules.exit_lane("to_us101", n)]
            if fallback and fallback[0] != lane:
                trip["change_from"] = fallback[0]
                trip["_changing"] = True
        trip["route"] = actual
        trip["in_lane"] = lane
        trip["out_lane"] = rules.exit_lane(actual, lane)
        trip["missed"] = False
        trip["_path"] = (actual, lane)
        lengths = tuple(p.length for p in rules.paths(actual, lane, hub))
        if "change_from" in trip:
            from lane_controls import change_path

            trip["_path"] = (actual, lane, "change")
            lengths = (change_path(hub, trip["change_from"], lane).length, *lengths[1:])
        routes[trip["_path"]] = lengths
    # Include all legal paths for later admitted corridor traffic.
    from lane_controls import MOVEMENTS

    for movement in MOVEMENTS:
        for lane in (1, 2):
            if rules.exit_lane(movement, lane):
                routes.setdefault(
                    (movement, lane),
                    tuple(p.length for p in rules.paths(movement, lane, hub)),
                )
    return first_flow.iter_frames(
        seed,
        routes,
        blocked=blocked,
        two_way=True,
        _lane={"trips": trips, "rules": rules},
        incoming=incoming,
        signal=signal,
        ticks=ticks,
        tick_snapshots=tick_snapshots,
        measure=measure,
        reserve_exit=reserve_exit,
    )


def simulate(seed, rules, hub, *, blocked=False, late=False):
    """Collect the streaming engine for existing replay consumers."""
    return list(iter_frames(seed, rules, hub, blocked=blocked, late=late))
