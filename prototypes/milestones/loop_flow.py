"""Synthetic stopped-queue merge using the accepted shared motion loop.

Map units and substeps are illustrative, not calibrated real-world measurements.
"""

from choice_flow import GAP, STEPS, LeaderLookup, StepDispatcher
from choice_flow import Trial as ChoiceTrial
from sim_identity import creation

__all__ = ["GAP", "LENGTH", "OPEN_STEP", "STEPS", "STOP_X", "Trial", "demand"]

LENGTH = 420
STOP_X = 125
OPEN_STEP = 230


def demand(seed):
    """Fixed arrivals, portable identities and only the two participating lanes."""
    result = []
    for slot, arrival, lane, kind in (
        (0, 50, 3, "car"),
        (1, 0, 2, "truck"),
        (2, 90, 2, "car"),
        (3, 91, 2, "car"),
        (4, 92, 2, "car"),
    ):
        record = creation(
            seed,
            "vehicle",
            slot,
            created_tick=arrival // STEPS,
            created_substep=arrival % STEPS,
            world="queued_merge",
        )
        result.append(
            {
                "slot": slot,
                "id": record["id"],
                "arrival": arrival,
                "lane": lane,
                "kind": kind,
                "route": "through",
                "created_tick": record["created_tick"],
                "created_substep": record["created_substep"],
                "profile": {
                    "patience": 8,
                    "threshold": 12,
                    "cooldown": 40,
                    "mixed": False,
                },
            }
        )
    return result


class Trial(ChoiceTrial):
    """Queued merge with rear-clear removal and observable demonstration holds."""

    def __init__(
        self,
        lookup: LeaderLookup | None,
        seed=42,
        *,
        dispatcher: StepDispatcher | None = None,
        allow_pass: bool | None = None,
    ):
        if allow_pass is not None and type(allow_pass) is not bool:
            raise ValueError("allow_pass must be a bool or None")
        self.allow_pass = allow_pass
        super().__init__(
            seed,
            mode="solo" if allow_pass else "required",
            requests=demand(seed),
            length=LENGTH,
            rear_exit=True,
            record_yields=True,
            lookup=lookup,
            dispatcher=dispatcher,
            stop_x=STOP_X,
            open_step=OPEN_STEP,
            **(
                {"optional_horizon": LENGTH, "record_brakes": True}
                if allow_pass is not None
                else {}
            ),
        )
        completed = set()
        for frame in self.frames:
            completed.update(
                e["slot"] for e in frame["events"] if e["event"] == "complete"
            )
            visible = {v["slot"] for v in frame["vehicles"]}
            frame["completed_slots"] = sorted(completed)
            frame["offmap_slots"] = sorted(
                r["slot"]
                for r in self.requests
                if r["arrival"] <= frame["step"]
                and r["slot"] not in visible
                and r["slot"] not in completed
            )
        self.holds = {
            "reserve": self._event_step("start", {0}),
            "queue": next(
                (
                    f["step"]
                    for f in self.frames
                    if sum(v["stopped"] for v in f["vehicles"]) == len(self.requests)
                    and any(v["slot"] == 0 and v["target"] == 2 for v in f["vehicles"])
                ),
                self.end,
            ),
            "release": self._event_step("finish", {0}),
            "exit": max(self._event_step("complete", {s}) for s in (0, 1)),
            "final": self.end,
        }

    def _event_step(self, event, slots):
        return next(
            (
                f["step"]
                for f in self.frames
                if any(e["event"] == event and e["slot"] in slots for e in f["events"])
            ),
            self.end,
        )
