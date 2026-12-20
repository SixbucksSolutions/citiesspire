"""Synthetic merge-to-exit weave; distances are illustrative map units."""

from choice_flow import BRAKE, CHANGE, GAP, MERGE_END, STEPS, Body, safe_change
from choice_flow import Trial as MotionTrial
from sim_identity import creation

LENGTH = 650
FORK = 480


def last_start(body):
    # Require the full lateral distance plus rear clearance and one
    # maximum-speed step of margin before the lane split.
    return FORK - CHANGE - body.length - body.top


class Trial(MotionTrial):
    """Identical demand except one ramp arrival; shared accepted motion rules."""

    def __init__(
        self,
        mode="open",
        seed=42,
        *,
        extra_requests=(),
        dispatcher=None,
        lookup=None,
        step_clock=None,
    ):
        if mode not in ("open", "closed"):
            raise ValueError("Unknown weave case")
        self.case = mode
        self.holds = []
        self.changed_slot = 2
        requests = []
        for slot, lane, arrival, kind, route in (
            (0, 1, 30, "car", "exit"),
            (1, 1, 4, "truck", "through"),
            (2, 3, 1 if mode == "closed" else 0, "truck", "exit"),
        ):
            requests.append(
                {
                    **creation(
                        seed,
                        "vehicle",
                        slot,
                        created_tick=arrival // STEPS,
                        created_substep=arrival % STEPS,
                        world="exit_weave",
                    ),
                    "slot": slot,
                    "lane": lane,
                    "arrival": arrival,
                    "kind": kind,
                    "route": route,
                }
            )
        requests.extend(extra_requests)
        self.cutoff = last_start(Body(requests[0], 1))
        super().__init__(
            seed,
            requests=requests,
            length=LENGTH,
            rear_exit=True,
            decision=self._decision,
            exit_only_lane=2,
            max_steps=1600,
            dispatcher=dispatcher,
            lookup=lookup,
            step_clock=step_clock,
        )
        self.mode = mode
        crossed = set()
        for frame in self.frames:
            for row in frame["vehicles"]:
                if row["x"] >= FORK and row["slot"] not in crossed:
                    crossed.add(row["slot"])
                    frame["events"].append(
                        {"event": "fork", "slot": row["slot"], "lane": row["lane"]}
                    )
        for outcome in self.outcomes.values():
            outcome["route_result"] = (
                "missed_exit"
                if outcome["status"] == "missed"
                else outcome.get("branch", "unfinished")
            )

    def _decision(self, car, cars, step):
        if car.lane == 3:
            return 2, "required", car.x >= 55
        if car.trip["slot"] != 0 or car.lane != 1:
            return 2, "required", False
        if car.x < MERGE_END:
            return 2, "required", False
        eligible = car.x <= last_start(car)
        safe = safe_change(car, cars, 2)
        neighbors = [other for other in cars if other is not car and 2 in other.lanes]
        front = min(
            (other for other in neighbors if other.x >= car.x),
            key=lambda other: (other.x, other.trip["slot"]),
            default=None,
        )
        back = max(
            (other for other in neighbors if other.x < car.x),
            key=lambda other: (other.x, -other.trip["slot"]),
            default=None,
        )
        if eligible or not self.holds or self.holds[-1]["eligible"]:
            self.holds.append(
                {
                    "step": step,
                    "slot": 0,
                    "x": car.x,
                    "speed": car.speed,
                    "lanes": car.lanes,
                    "eligible": eligible,
                    "safe": safe,
                    "front_slot": None if front is None else front.trip["slot"],
                    "back_slot": None if back is None else back.trip["slot"],
                    "front_gap": None
                    if front is None
                    else front.x - front.length - car.x,
                    "back_gap": None if back is None else car.x - car.length - back.x,
                    "front_required": GAP + car.speed**2 / (2 * BRAKE) + car.speed,
                    "back_required": None
                    if back is None
                    else GAP + back.speed**2 / (2 * BRAKE) + back.speed,
                    "following_gap": min(
                        (
                            other.x - other.length - car.x
                            for other in cars
                            if other is not car
                            and 1 in other.lanes
                            and other.x >= car.x
                        ),
                        default=None,
                    ),
                    "decision": "start"
                    if eligible and safe
                    else "hold"
                    if eligible
                    else "committed_through",
                }
            )
        return 2, "required", eligible
