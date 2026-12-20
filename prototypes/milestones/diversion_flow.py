"""An in-flight turn restriction on the shared motion loop.

Two requests and the warning clock come from the portable last-exit case.
The approach, directed movements and finite receiving lane are synthetic.
Routing uses the history-sensitive junction rules credited in path_rules.py.
"""

from dataclasses import asdict

import fixture_diversion
import fixture_lab
from choice_flow import CHANGE, GAP, STEPS, Trial
from fixture_format import FIXTURES, SEED
from path_rules import Link, Network
from sim_identity import creation

MODES = ("original", "detour", "isolated")
LEAD, FOCUS = 38, 60
APPROACH, FORK, RETURN, RECEIVER = 30, 230, 350, 500
STOP_X, LENGTH, OPEN_STEP = 560, 600, 520
LANES = {"freeway": 1, "surface": 2}
# The ban is on the turn from this approach. A vehicle already through
# the fork keeps its legal prefix even when the movement closes behind it.
DIRECT = ("us101", "junction", "freeway")
ALTERNATE = ("us101", "junction", "surface")
BANS = {"original": (), "detour": (DIRECT,), "isolated": (DIRECT, ALTERNATE)}
MOVES = {
    "us101": ("junction",),
    "junction": ("freeway", "surface"),
    "freeway": ("receiver",),
    "surface": ("receiver",),
}


def network():
    # Link ticks are policy costs. The motion loop determines travel time.
    return Network(
        {
            key: Link(key, start, end, cost, 1)
            for key, start, end, cost in (
                ("us101", "origin", "approach", 1),
                ("junction", "approach", "fork", 5),
                ("freeway", "fork", "join", 7),
                ("surface", "fork", "join", 9),
                ("receiver", "join", "destination", 3),
            )
        },
        MOVES,
    )


class Routing:
    """Choose from the occupied segment, never restart from the origin."""

    def __init__(self, seed, mode, *, late=True):
        if mode not in MODES or type(late) is not bool:
            raise ValueError("Expected a diversion mode and boolean report timing")
        self.mode = mode
        self.graph = network()
        self.bans = BANS[mode]
        if seed == SEED and type(seed) is int:
            body = fixture_lab.load(FIXTURES / "diversion.json", "diversion")["body"]
        else:
            body = fixture_diversion.make("diversion", seed)
        if late:
            fixture_diversion.change("diversion", body)
        fixture_diversion.validate("diversion", seed, body)
        inputs = body["inputs"]
        trips = {r["slot"]: r for r in body["creation"]["requests"]}
        self.origin_tick = trips[LEAD]["created_tick"]
        self.requests = [
            {
                **trips[slot],
                "arrival": (trips[slot]["created_tick"] - self.origin_tick) * STEPS,
                "lane": 1,
                "route": "through",
            }
            for slot in (LEAD, inputs["target_slot"])
        ]
        if inputs["target_slot"] != FOCUS or inputs["steps_per_turn"] != STEPS:
            raise ValueError("Incompatible diversion case")
        self.report_tick = next(
            cmd["after_tick"] for cmd in inputs["commands"] if cmd["action"] == "warn"
        )
        self.report = (self.report_tick + 1 - self.origin_tick) * STEPS
        self.closure = self.requests[1]["arrival"] + 2 * STEPS
        self.decision = max(self.report, self.closure)
        self.plans = {}
        self.history = {}

    def layout(self, seed):
        return {
            "segments": [
                {
                    **asdict(link),
                    **creation(
                        seed,
                        "segment",
                        link.key,
                        created_tick=0,
                        world="integrated_diversion",
                    ),
                }
                for link in self.graph.links.values()
            ],
            "movements": MOVES,
            "branch_lanes": LANES,
            "stations": [APPROACH, FORK, RETURN, RECEIVER, STOP_X, LENGTH],
        }

    def plan(self, body, step, events):
        slot = body.trip["slot"]
        new = slot not in self.history
        if new:
            self.history[slot] = ("us101",)
            events.append({"event": "enter", "slot": slot, "segment": "us101"})
        if not new and (step != self.decision or slot != FOCUS or not self.bans):
            return True
        prefix = self.history[slot]
        bans = self.bans if step >= self.decision else ()
        suffix = self.graph.route(prefix[-1], "receiver", bans, history=prefix[:-1])
        plan = prefix[:-1] + suffix if suffix else None
        self.plans[slot] = plan
        events.append(
            {
                "event": "plan",
                "slot": slot,
                "prefix": list(prefix),
                "path": list(plan) if plan else None,
                "bans": [list(ban) for ban in bans],
                "report_tick": self.report_tick if bans else None,
            }
        )
        return plan is not None

    def steer(self, body, _cars, _step):
        branch = self.plans[body.trip["slot"]][2]
        lane = LANES[branch] if body.x < RETURN else 1
        return lane, "required", body.lane != lane

    def limit(self, body):
        # Leave enough road to finish the merge even when a leader holds
        # the gap. No reservation means no entry into the single-lane exit.
        if body.lane == 2 and body.target is None:
            return RECEIVER - CHANGE - body.length - GAP
        return float("inf")

    def entered(self, body, events):
        slot = body.trip["slot"]
        prefix = self.history[slot]
        segment = None
        if len(prefix) == 1 and body.x >= APPROACH:
            segment = "junction"
        elif len(prefix) == 2 and body.x >= FORK:
            segment = "freeway" if body.lane == 1 else "surface"
        elif len(prefix) == 3 and body.x >= RECEIVER:
            if body.lane != 1:
                raise ValueError("Receiving lane unavailable")
            segment = "receiver"
        if segment:
            prefix += (segment,)
            if body.target is not None or prefix != self.plans[slot][: len(prefix)]:
                raise ValueError("Entered a segment outside the legal plan")
            self.history[slot] = prefix
            events.append({"event": "enter", "slot": slot, "segment": segment})


def simulate(routing, lookup, dispatcher=None):
    trial = Trial(
        requests=routing.requests,
        length=LENGTH,
        rear_exit=True,
        stop_x=STOP_X,
        open_step=OPEN_STEP,
        decision=routing.steer,
        routing=routing,
        record_yields=True,
        lookup=lookup,
        dispatcher=dispatcher,
    )
    if trial.frames[-1]["counts"]["unfinished"]:
        raise ValueError("Diversion did not drain")
    return trial
