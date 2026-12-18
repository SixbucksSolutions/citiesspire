"""Matched crowdsourced and municipal reports using the same guidance rule."""

from functools import partial

from adoption import AdoptionFlow
from adoption_study import _run
from city_feed import Measurements, driver_forecast
from corridor import LENGTHS
from detour import Decision, stock
from incident import BLOCK_END
from motion import STEPS
from replay_inputs import ReplayCase
from signal_eta import score
from signals import ActuatedSignal
from traffic import RUN_LENGTH
from trip_report import compare_trips

REQUEST_TICK = 12
EXPIRY_TICK = 36
REPORT_TICKS = {"crowd": 28, "city": 16}


class ConnectedFlow(AdoptionFlow):
    """Identical local signal control for both feeds. Only the city publishes it."""

    def __init__(self, *args, publish=False, **kwargs):
        super().__init__(*args, **kwargs)
        self.controller = ActuatedSignal()
        self.measurements = Measurements() if publish else None
        self.forecasts = {}

    def assign_routes(self, eligible):
        if self.measurements is not None:
            self.city_feed = self.measurements.bulletin(self.signal)
            self.forecasts = {
                body.trip.id: driver_forecast(
                    road,
                    body,
                    group,
                    self.signal,
                    road == "freeway"
                    and self.blocked
                    and body.lateral > 0
                    and body.rear <= BLOCK_END,
                )
                for road, group in (
                    ("freeway", self.freeway.bodies),
                    ("surface", self.surface),
                )
                for body in group
            }
        return super().assign_routes(eligible)

    def advance(self, eligible, *, select, roads, capacity):
        departures = super().advance(
            eligible, select=select, roads=roads, capacity=capacity
        )
        if self.measurements is not None:
            self.measurements.observe(self.tick, self.frames)
        return departures


class _FeedTrace:
    def __init__(self, trace, feed):
        self.trace = trace
        self.feed = feed

    def emit(self, event, tick, **fields):
        self.trace.emit("feed_tick", tick, feed=self.feed, **fields)


def _inputs(seed, feed):
    return ReplayCase(
        f"{feed} report",
        seed,
        "last_exit",
        (
            (0, "build_surface"),
            (0, "build_freeway"),
            (REQUEST_TICK, "block_right"),
            (REPORT_TICKS[feed], "warn"),
            (EXPIRY_TICK, "clear_right"),
        ),
    )


def route_probe(seed, percent, workers, decisions):
    """Change one driver's rule. Prefer slot 46 without looking at outcomes."""
    eligible = [
        (d["tick"], d["slot"], ident)
        for ident, d in decisions.items()
        if d["warned"] and d["original"] == "freeway"
    ]
    if not eligible:
        return None
    # Follow the same example driver across seeds when subscribed. Never
    # select on the basis of a realized travel time or a favorable decision.
    tick, slot, target = min(
        eligible, key=lambda item: (item[1] != 46, item[0], item[1])
    )
    records = []
    estimates = []
    for criterion in ("observed", "total"):

        def choose(observation, field=criterion):
            if observation.vehicle_id != target:
                return stock(observation)
            costs = score(observation)
            estimates.append(costs)
            road = min(("freeway", "surface"), key=lambda name: costs[name][field])
            return Decision(road, f"Lowest {field} ETA")

        row, history = _run(
            _inputs(seed, "city"),
            percent,
            workers,
            None,
            choose,
            report_after=REPORT_TICKS["city"],
            flow_factory=partial(ConnectedFlow, publish=True),
        )
        if row["replay"]["difference"]:
            raise ValueError("signal route probe changed on replay")
        records.append(history)
    if len(estimates) != 4 or any(costs != estimates[0] for costs in estimates):
        raise ValueError("signal route inputs differ")
    report = compare_trips(*records)
    pair = next(item for item in report["outcomes"] if item["id"] == target)
    for key, history in zip(("baseline", "candidate"), records, strict=True):
        stopped = 0
        for record in history:
            for step in record["steps"]:
                body = step["occupancy"].get(target)
                if (
                    body
                    and not body["speed"]
                    and record["signal"]["green"] != body["road"]
                    and body["front"] >= LENGTHS[body["road"]] - 100
                ):
                    stopped += 1
        pair[key]["stopped_on_red"] = stopped / STEPS
    return {"slot": slot, "tick": tick, "estimates": estimates[0], "trip": pair}


def compare_feeds(seed=42, *, percent=30, workers=4, trace=None, actuated=False):
    """Positive savings favor municipal delivery; unmatched replays suppress results.

    Both feeds share demand, subscription IDs, stock decisions and closure inputs.
    Report delivery occurs after its named completed tick and expires after 36.
    """
    if type(seed) is not int:
        raise ValueError("seed must be an integer")
    if type(percent) is not int or percent not in (0, 30, 100):
        raise ValueError("percent must be 0, 30 or 100")
    if type(workers) is not int or not 2 <= workers <= 64:
        raise ValueError("choose 2 to 64 workers for comparison")
    rows, histories = {}, {}
    for feed, report_tick in REPORT_TICKS.items():
        row, records = _run(
            _inputs(seed, feed),
            percent,
            workers,
            _FeedTrace(trace, feed) if trace else None,
            stock,
            report_after=report_tick,
            flow_factory=partial(ConnectedFlow, publish=feed == "city")
            if actuated
            else AdoptionFlow,
        )
        row.update(report_tick=report_tick, delay=report_tick - REQUEST_TICK)
        rows[feed], histories[feed] = row, records
    crowd = rows["crowd"]
    # Check actual demand/cohorts and physical onset, not just configuration labels.
    left, right = histories["crowd"], histories["city"]
    if [r["events"]["arrivals"] for r in left] != [
        r["events"]["arrivals"] for r in right
    ]:
        raise ValueError("feed demand differs")
    for feed in rows:
        if {i for i, d in rows[feed]["decisions"].items() if d["guided"]} != {
            i for i, d in crowd["decisions"].items() if d["guided"]
        }:
            raise ValueError("feed subscriptions differ")

    def onset(records):
        return next(
            (
                (r["tick"], step)
                for r in records
                for step, sample in enumerate(r["steps"], 1)
                if sample["blocked"]
            ),
            None,
        )

    if onset(left) is None or onset(left) != onset(right):
        raise ValueError("feed active closure onset differs")
    matched = all(row["replay"]["difference"] is None for row in rows.values())
    report = compare_trips(left, right) if matched else None
    if actuated and matched:
        rows["city"]["probe"] = route_probe(
            seed, percent, workers, rows["city"]["decisions"]
        )
        rows["city"]["bulletins"] = [
            {
                **row["city_feed"],
                "drivers": row["forecasts"],
            }
            for row in right
        ]
    return {
        **rows,
        "report": report,
        "summary": {
            "matched_ticks": sum(r["replay"]["matched_ticks"] for r in rows.values()),
            "total_ticks": 2 * RUN_LENGTH,
        },
    }
