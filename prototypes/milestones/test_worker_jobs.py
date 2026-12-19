"""Worker computations remain deterministic under arbitrary batch completion."""

import unittest
from concurrent.futures import ThreadPoolExecutor
from functools import partial

from incident import (
    IncidentFlow,
    demand,
    make_city,
    motion_proposals,
    proposed_move,
)
from motion import Body
from traffic import compute
from turn import Vehicle
from warning import EARLY_TICK, WarningFlow
from warning import make_city as warning_city


def inline(work, inputs):
    return work(inputs)


class ReverseDispatch:
    def __init__(self):
        self.calls = 0
        self.jobs = 0
        self.motion_jobs = 0

    def __call__(self, work, inputs):
        self.calls += 1
        results = []
        for item in reversed(inputs):
            self.jobs += 1
            self.motion_jobs += work is motion_proposals
            results.extend(work((item,)))
        return results


def replay(city, flow, dispatch):
    records = []
    for tick in range(1, 61):
        if isinstance(flow, IncidentFlow) and tick in (13, 37):
            flow.set_blocked(tick == 13)
        event = city.step(dispatch, flow=flow)
        if isinstance(flow, WarningFlow) and tick == EARLY_TICK:
            flow.warn(tick)
        records.append((event, tuple(flow.frames)))
    return records


class WorkerJobsTests(unittest.TestCase):
    def test_motion_proposals_match_motion_for_every_room(self):
        for kind in ("car", "truck"):
            for speed in range(16):
                body = Body(Vehicle.seeded(72, speed, "us101", kind), 100, speed)
                for road in ("freeway", "surface"):
                    proposal = dict(motion_proposals(((body, road),)))[body.trip.id]
                    for room in range(-2, 100):
                        self.assertEqual(
                            proposed_move(proposal, body, body.front + room, road),
                            body.move(body.front + room, road),
                        )

    def test_incident_demand_preserves_api_and_seeded_draws(self):
        reverse = ReverseDispatch()
        for seed in (0, 42, 73):
            for tick in range(60):
                self.assertEqual(
                    demand(seed, tick), demand(seed, tick, dispatch=reverse)
                )
        self.assertGreater(reverse.jobs, reverse.calls)

    def test_reversed_completion_matches_every_frame(self):
        for seed in (42, 73):
            for factory, flow_type in (
                (make_city, IncidentFlow),
                (warning_city, WarningFlow),
            ):
                with self.subTest(seed=seed, model=flow_type.__name__):
                    reverse = ReverseDispatch()
                    default = (
                        WarningFlow(seed)
                        if flow_type is WarningFlow
                        else IncidentFlow()
                    )
                    flow = (
                        WarningFlow(seed, dispatch=reverse)
                        if flow_type is WarningFlow
                        else IncidentFlow(reverse)
                    )
                    self.assertEqual(
                        replay(factory(seed), default, inline),
                        replay(factory(seed), flow, reverse),
                    )
                    self.assertGreater(reverse.motion_jobs, 100)
                    if flow_type is WarningFlow:
                        assert isinstance(default, WarningFlow)
                        assert isinstance(flow, WarningFlow)
                        self.assertEqual(default.route, flow.route)
                        self.assertEqual(default.departure_tick, flow.departure_tick)

    def test_existing_thread_dispatch_executes_real_motion_jobs(self):
        expected = replay(make_city(), IncidentFlow(), inline)
        with ThreadPoolExecutor(max_workers=4) as pool:
            dispatch = partial(compute, pool=pool, partitions=8)
            self.assertEqual(
                expected,
                replay(make_city(), IncidentFlow(dispatch), dispatch),
            )


if __name__ == "__main__":
    unittest.main()
