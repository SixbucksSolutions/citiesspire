"""Pure paired trip timings from committed replay tick records.

Elapsed time starts at the demand tick's beginning, including off-map wait.
Departures in each substep are cumulative: only their first occurrence counts.
An unfinished pair never contributes an inferred saving or loss.
"""


def _read(ticks):
    if not ticks or [r["tick"] for r in ticks] != list(range(1, len(ticks) + 1)):
        raise ValueError(
            "trip report requires a complete contiguous window from tick 1"
        )
    width = len(ticks[0]["steps"])
    if not width or any(len(r["steps"]) != width for r in ticks):
        raise ValueError("inconsistent substep window")
    trips = {}
    for record in ticks:
        tick = record["tick"]
        for ident in record["events"]["arrivals"]:
            if ident in trips:
                raise ValueError("duplicate demand identity")
            trips[ident] = {
                "identity": None,
                "demand_tick": tick,
                "route": None,
                "completion": None,
            }
        for identity in record["waiting"] + record["events"]["crossings"]:
            ident = identity["id"]
            if ident not in trips:
                raise ValueError("identity outside demand window")
            previous = trips[ident]["identity"]
            if previous is not None and previous != identity:
                raise ValueError("vehicle identity changed within run")
            trips[ident]["identity"] = dict(identity)
        choice = record.get("choice")
        for ident, decision in record.get("decisions", {}).items():
            if ident not in record["events"]["arrivals"] or decision["route"] not in (
                "surface",
                "freeway",
            ):
                raise ValueError("invalid fork decision")
            trips[ident]["route"] = decision["route"]
        if choice and choice.get("route") in ("surface", "freeway"):
            target = trips.get(choice["driver"])
            if target is not None:
                if target["route"] not in (None, choice["route"]):
                    raise ValueError("driver decision changed after fork")
                target["route"] = choice["route"]
        for substep, sample in enumerate(record["steps"], 1):
            for ident, body in sample["occupancy"].items():
                if ident not in trips:
                    raise ValueError("occupancy outside demand window")
                route = body["road"]
                trip = trips[ident]
                if route in ("freeway", "surface"):
                    if trip["route"] not in (None, route):
                        raise ValueError("vehicle route changed after fork")
                    trip["route"] = route
                identity = trip["identity"]
                if identity and any(body[k] != identity[k] for k in ("slot", "kind")):
                    raise ValueError("occupancy identity mismatch")
            for ident in sample["departures"]:
                if ident not in trips:
                    raise ValueError("departure outside demand window")
                trip = trips[ident]
                if trip["completion"] is None:
                    trip["completion"] = (tick, substep)
    if any(t["identity"] is None for t in trips.values()):
        raise ValueError("missing full demand identity")
    return width, trips


def _outcome(trip, width):
    completion = trip["completion"]
    return {
        "route": trip["route"],
        "status": "completed" if completion else "unfinished",
        "completion_tick": completion[0] if completion else None,
        "completion_substep": completion[1] if completion else None,
        "elapsed_ticks": (
            completion[0] - trip["demand_tick"] + completion[1] / width
            if completion
            else None
        ),
    }


def compare_trips(baseline_ticks, candidate_ticks):
    """Compare identical demand and windows; positive net savings favor candidate.

    Route groups describe switched routes (in either direction), or unchanged
    freeway/surface trips. Unknown routes of never-admitted trips remain None.
    Counts and times in groups include only pairs completed in both runs.
    """
    width, baseline = _read(baseline_ticks)
    candidate_width, candidate = _read(candidate_ticks)
    if len(baseline_ticks) != len(candidate_ticks) or width != candidate_width:
        raise ValueError("mismatched observation windows")
    if baseline.keys() != candidate.keys() or any(
        (trip["identity"], trip["demand_tick"])
        != (candidate[ident]["identity"], candidate[ident]["demand_tick"])
        for ident, trip in baseline.items()
    ):
        raise ValueError("mismatched demand or vehicle identity")
    groups: dict[str, dict[str, int | float]] = {
        name: dict.fromkeys(
            (
                "paired_completed",
                "gainers",
                "losers",
                "unchanged",
                "ticks_gained",
                "ticks_lost",
                "net_saved",
            ),
            0,
        )
        for name in ("total", "changed", "freeway", "surface")
    }
    outcomes, unfinished = [], []
    for ident, trip in baseline.items():
        other = candidate[ident]
        left, right = _outcome(trip, width), _outcome(other, width)
        routes = (left["route"], right["route"])
        group = "changed" if routes[0] != routes[1] else routes[0]
        if None in routes:
            group = None
        saved = None
        if trip["completion"] and other["completion"]:
            if group is None:
                raise ValueError("completed trip missing observed route")
            a, b = trip["completion"], other["completion"]
            saved_steps = (a[0] - b[0]) * width + a[1] - b[1]
            saved = saved_steps / width
            for name in ("total", group):
                counts = groups[name]
                counts["paired_completed"] += 1
                counts[
                    "gainers" if saved > 0 else "losers" if saved < 0 else "unchanged"
                ] += 1
                counts["ticks_gained"] += max(saved_steps, 0)
                counts["ticks_lost"] += max(-saved_steps, 0)
                counts["net_saved"] += saved_steps
        else:
            unfinished.append(
                {
                    "id": ident,
                    "baseline_status": left["status"],
                    "candidate_status": right["status"],
                }
            )
        outcomes.append(
            {
                "id": ident,
                "identity": trip["identity"],
                "demand_tick": trip["demand_tick"],
                "group": group,
                "baseline": left,
                "candidate": right,
                "saved_ticks": saved,
            }
        )
    # Sum integer movement steps before converting to ticks, including exact ties.
    for counts in groups.values():
        for field in ("ticks_gained", "ticks_lost", "net_saved"):
            counts[field] /= width
    return {
        "window": {"start": 1, "end": len(baseline_ticks), "substeps_per_tick": width},
        "groups": groups,
        "outcomes": outcomes,
        "unfinished": unfinished,
    }
