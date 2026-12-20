"""Run the accepted exit weave under a ramp-heavy burst and two ownership plans."""

from copy import deepcopy
from time import perf_counter_ns

import native_leader
from choice_flow import ACCEL, BRAKE, CHANGE, GAP, MERGE_END, STEPS, PythonLookup
from handoff_study import validate
from handoff_workers import Team
from native_study import RecordingLookup
from sim_identity import creation, json_bytes
from trace_ids import SCHEMA, new_run_id, new_session_id
from turn_export import TurnStream
from weave_flow import FORK, LENGTH, Trial

ORIGINAL = 420
UPSTREAM = 180
# Step 239 is the last movement of zero-based traffic tick 19.
TRANSFER = 20 * STEPS - 1
POLICIES = ("one", "fixed", "shifted")
WORLD = "busy-merge-v001"


def surge(seed):
    """Add 27 requests to #0069's three open-gap trips, mostly on ramp 3."""
    for j in range(27):
        slot = j + 3
        arrival = 125 + 3 * j
        lane = (3, 3, 2, 3, 1, 3)[j % 6]
        yield {
            **creation(
                seed,
                "vehicle",
                slot,
                created_tick=arrival // STEPS,
                created_substep=arrival % STEPS,
                world=WORLD,
            ),
            "slot": slot,
            "arrival": arrival,
            "lane": lane,
            "kind": "truck" if j % 9 == 4 else "car",
            "route": "through" if lane == 1 else "exit",
        }


class BusyTeam(Team):
    """The current owner finishes both phases before a new cut takes effect."""

    def __init__(self, policy):
        if policy not in POLICIES:
            raise ValueError("Unknown worker policy")
        super().__init__(1 if policy == "one" else 2)
        self.policy = policy

    def boundary(self, step):
        return UPSTREAM if self.policy == "shifted" and step >= TRANSFER else ORIGINAL

    def region(self, x):
        # During commit the receipt for this step has not yet been appended.
        # Newly admitted vehicles are always at zero on the upstream side.
        return int(self.workers == 2 and x >= self.boundary(len(self.frames)))


class TickClock:
    """Measure movement time including dispatch, trace assembly and ownership.

    Report the final partial tick separately. Host time never enters a turn.
    """

    def __init__(self):
        self.started = 0
        self.ticks = []
        self.last = 0

    def mark(self, completed):
        now = perf_counter_ns()
        if not completed:
            self.started = now
        else:
            if not (completed - 1) % STEPS:
                self.ticks.append(0)
            self.ticks[-1] = now - self.started
            if completed % STEPS == 0:
                self.started = now
        self.last = completed

    def report(self):
        complete, tail = divmod(self.last, STEPS)
        if not complete:
            raise ValueError("No complete traffic tick")
        tick = max(range(complete), key=self.ticks.__getitem__)
        return {
            "worst_us": (self.ticks[tick] + 999) // 1000,
            "tick": tick,
            "steps": STEPS,
            "count": complete,
            "tail_steps": tail,
            "tail_us": (self.ticks[-1] + 999) // 1000 if tail else 0,
        }


class Run:
    """Execute a real team with the same demand and canonical turn contract."""

    def __init__(self, policy, seed=42, *, benchmark=True):
        self.seed = seed
        self.queries = []
        self.clock = TickClock()
        with BusyTeam(policy) as team:
            self.team = team
            lookup = (
                PythonLookup() if policy == "one" else native_leader.build().lookup()
            )
            self.trial = Trial(
                "open",
                seed,
                extra_requests=surge(seed),
                dispatcher=team,
                lookup=RecordingLookup(lookup, self.queries),
                step_clock=self.clock.mark if benchmark else None,
            )
        self.end = self.trial.end
        self.exits = {
            event["slot"]: frame["step"]
            for frame in self.trial.frames
            for event in frame["events"]
            if event["event"] == "complete"
        }
        self.decisions = {test["step"]: test for test in self.trial.holds}
        self.transfers = self.audit()

    def audit(self):
        """Independently check the intended cut against every actual movement."""

        def expected(step):
            return (
                UPSTREAM
                if self.team.policy == "shifted" and step >= TRANSFER
                else ORIGINAL
            )

        transfers = validate(self, self.team, boundary_at=expected)
        if any(
            outcome["status"] != "completed" for outcome in self.trial.outcomes.values()
        ):
            raise ValueError("Incomplete or missed trip in busy merge")
        return transfers

    def setup(self):
        return {
            "scenario": "busy_merge",
            "duration": self.end,
            "steps_per_tick": STEPS,
            "demand": deepcopy(self.trial.requests),
            "layout": {
                "length": LENGTH,
                "fork": FORK,
                "merge_end": MERGE_END,
                "last_start": self.trial.cutoff,
                "lanes": [
                    {
                        "lane": i,
                        "role": role,
                        **creation(
                            self.seed, "lane", i, created_tick=0, world="exit_weave"
                        ),
                    }
                    for i, role in ((1, "through"), (2, "exit"), (3, "ramp"))
                ],
            },
            "inputs": {
                "model": WORLD,
                "gap": GAP,
                "brake_limit": BRAKE,
                "acceleration": ACCEL,
                "change_distance": CHANGE,
                "rear_exit": True,
                "ramp_start": 55,
            },
        }

    def sample(self, step):
        if type(step) is not int or not 0 <= step <= self.end:
            raise ValueError("Step outside busy merge")
        row = deepcopy(self.trial.frames[step])
        row["substep"] = step % STEPS
        row["counts"]["brake_events"] = row["counts"].pop("braking")
        if step in self.decisions:
            row["decision"] = deepcopy(self.decisions[step])
        if step == self.end:
            row["outcomes"] = []
            for k in sorted(self.trial.outcomes):
                trip = self.trial.outcomes[k].copy()
                trip["brake_events"] = trip.pop("braking")
                row["outcomes"].append(trip)
        return row

    def turns(self):
        stream = TurnStream()
        host = {
            "schema": SCHEMA,
            "seed": self.seed,
            "demo": True,
            "session_id": new_session_id(),
            "run_id": new_run_id(),
        }
        stream.consume(dict(host, event="run_start", tick=0, **self.setup()))
        for step in range(self.end + 1):
            turn = stream.consume(
                dict(host, event="busy_frame", tick=step, sample=self.sample(step))
            )
            if turn is None:
                raise ValueError("Missing busy merge projection")
            yield json_bytes(turn) + b"\n"
