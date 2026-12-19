"""Bounded detour binding experiment over unchanged traffic replay machinery.

Host correlation and observer diagnostics are deliberately separate from the
canonical simulation records. Only the selected decision enters the engine.
"""

import json
from dataclasses import dataclass, replace
from typing import cast

from binding_wire import Session, WireError
from detour import Decision, Observation, stock
from example_policy import SurfaceLimit
from incident import inline
from replay import Replay
from replay_inputs import suite
from traffic import RUN_LENGTH
from traffic_checkpoint import checkpoint, commit, restore
from warning import EARLY_TICK, FORK_TICK, WarningFlow


@dataclass
class Run:
    turns: list[bytes]
    records: list[dict]
    decision: Decision
    observation: Observation
    seen: str | None
    observer_error: str | None
    cut: int | None


def run(
    seed: int,
    *,
    session: Session | None = None,
    model: str = "stock.v1",
    observe: bool = False,
    resume: bool = False,
) -> Run:
    """Commit sixty turns, optionally restoring immediately before the fork.

    With no session the chosen rule executes in Python. ``model='python'``
    keeps the stock Python rule while allowing a session to observe it.
    Checkpoints retain the existing stock-only validation: the selected
    stateless callback is attached only after restoration has succeeded.
    """
    if model not in ("stock.v1", "limit0.v1", "python"):
        raise ValueError("unsupported binding replay model")
    if observe and session is None:
        raise ValueError("an observer requires a binding session")
    reference = SurfaceLimit(0) if model == "limit0.v1" else stock

    def decide(observation: Observation) -> Decision:
        if session is None or model == "python":
            return reference(observation)
        return session.decide([observation], model=model)[0]

    case = next(c for c in suite(seed) if (EARLY_TICK, "warn") in c.commands)
    # Keep the exact stock callable for checkpoint compatibility until the cut.
    engine = Replay(case, inline, policy=stock if resume else decide)
    turns: list[bytes] = []
    cut = FORK_TICK - 1 if resume else None
    if cut is not None:
        for _ in range(cut):
            turns.append(commit(engine))
        engine = restore(checkpoint(engine), inline)
        if session is not None:
            session.restart()
        cast(WarningFlow, engine.flow).policy = decide

    seen = None
    observer_error = None
    delivered = False
    while len(turns) < RUN_LENGTH:
        turns.append(commit(engine))
        flow = cast(WarningFlow, engine.flow)
        if observe and not delivered and flow.decision is not None:
            # Delivery happens after the actual fork turn has committed, and
            # receives detached values rather than mutable engine references.
            delivered = True
            assert session is not None and flow.observation is not None
            try:
                seen = session.observe(
                    replace(flow.observation), replace(flow.decision)
                )
            except WireError as error:
                observer_error = error.code
            except Exception:  # noqa: BLE001 - best-effort observer cannot abort traffic
                # An injected trusted transport can also fail outside the wire
                # contract. Its failure must never abort or rewrite traffic.
                observer_error = "runtime"
    flow = cast(WarningFlow, engine.flow)
    assert flow.decision is not None and flow.observation is not None
    return Run(
        turns,
        [json.loads(line) for line in turns],
        flow.decision,
        flow.observation,
        seen,
        observer_error,
        cut,
    )
