"""Price a simulated municipal report against the same crowd-only incident.

Connected Roads is inspired by Waze for Cities. See ../../CREDITS.md.
All amounts are illustrative game credits. No external feed is contacted.
"""

import argparse
import json
from dataclasses import asdict, dataclass

from connected import compare_feeds
from traffic import RUN_LENGTH


@dataclass(frozen=True)
class Program:
    """Incremental city costs relative to the crowd-only baseline."""

    new_segments: int = 4
    sensor_price: int = 3000
    existing_segments: int = 6
    retrofit_price: int = 5000
    center: int = 78000
    monthly_it: int = 1000
    months: int = 60

    def __post_init__(self):
        if (
            any(type(v) is not int or v < 0 for v in asdict(self).values())
            or not self.months
        ):
            raise ValueError(
                "use nonnegative whole credits and counts, and a positive term"
            )

    def budget(self, incidents, net_ticks):
        if type(incidents) is not int or incidents < 1:
            raise ValueError("use a positive number of comparable incidents per month")
        sensors = self.new_segments * self.sensor_price
        retrofit = self.existing_segments * self.retrofit_price
        capital = sensors + retrofit + self.center
        monthly = capital / self.months + self.monthly_it
        # Never convert unobserved trips into savings or price a net loss.
        saved = net_ticks * incidents if net_ticks is not None else None
        return {
            "assumptions": asdict(self),
            "incidents_per_month": incidents,
            "new_sensors": sensors,
            "retrofits": retrofit,
            "capital": capital,
            "monthly": monthly,
            "monthly_ticks_saved": saved,
            "credits_per_tick": monthly / saved
            if saved is not None and saved > 0
            else None,
        }


def study(
    seed=42,
    *,
    percent=30,
    workers=4,
    incidents=4,
    program=Program(),
    trace=None,
    actuated=False,
):
    """Measure the single incident before applying a monthly budget assumption."""
    if trace:
        trace.emit(
            "run_start",
            0,
            scenario="connected_roads",
            actuated=actuated,
            percent=percent,
            workers=workers,
            program=asdict(program),
            incidents_per_month=incidents,
        )
    try:
        result = compare_feeds(
            seed, percent=percent, workers=workers, trace=trace, actuated=actuated
        )
        summary = result["summary"]
        summary["actuated"] = int(actuated)
        report = result["report"]
        if report is not None:
            total = report["groups"]["total"]
            net = total["net_saved"] if total["paired_completed"] else None
            budget = program.budget(incidents, net)
            result["budget"] = budget
            summary.update(
                seed=seed,
                percent=percent,
                paired=total["paired_completed"],
                unfinished=len(report["unfinished"]),
                faster=total["gainers"],
                slower=total["losers"],
                ticks_gained=total["ticks_gained"],
                ticks_lost=total["ticks_lost"],
                net_ticks=net,
                incidents=incidents,
                monthly=budget["monthly"],
                credits_per_tick=budget["credits_per_tick"],
            )
            for feed in ("crowd", "city"):
                for field in ("report_tick", "delay", "warned", "diverted"):
                    summary[f"{feed}_{field}"] = result[feed][field]
            probe = result["city"].get("probe")
            if probe:
                summary.update(
                    probe_slot=probe["slot"],
                    probe_net_ticks=probe["trip"]["saved_ticks"],
                )
        if trace:
            trace.finish("complete", RUN_LENGTH, connected=summary, comparison=result)
        return result
    finally:
        if trace and not trace.closed:
            trace.finish("error", 0)


def arguments(description):
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument(
        "--signals",
        dest="actuated",
        action="store_true",
        help="enable the experimental traffic-actuated signal on both feeds",
    )
    parser.add_argument("--percent", type=int, choices=(0, 30, 100), default=30)
    parser.add_argument(
        "--incidents",
        type=int,
        choices=(1, 4, 12),
        default=4,
        help="comparable closures per month for the cost calculation",
    )
    parser.add_argument("--workers", type=int, choices=(2, 4, 8, 16), default=4)
    return parser.parse_args()


if __name__ == "__main__":
    args = arguments(__doc__)
    result = study(**vars(args))
    print(json.dumps(result, sort_keys=True))
    raise SystemExit(1 if result["report"] is None else 0)
