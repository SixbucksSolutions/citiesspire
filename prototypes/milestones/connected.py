"""Matched crowdsourced and municipal reports using the same guidance rule."""

from adoption_study import _run
from detour import stock
from replay_inputs import ReplayCase
from traffic import RUN_LENGTH
from trip_report import compare_trips

REQUEST_TICK = 12
EXPIRY_TICK = 36
REPORT_TICKS = {"crowd": 28, "city": 16}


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


def compare_feeds(seed=42, *, percent=30, workers=4, trace=None):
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
    return {
        **rows,
        "report": report,
        "summary": {
            "matched_ticks": sum(r["replay"]["matched_ticks"] for r in rows.values()),
            "total_ticks": 2 * RUN_LENGTH,
        },
    }
