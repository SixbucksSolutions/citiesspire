"""Run a small scripted San Francisco build with the selected milestone packs."""

import argparse
from pathlib import Path
from time import perf_counter_ns

from milestones import MilestoneSystem
from roads import Connectivity
from rules import catalog

STOCK = Path(__file__).with_name("stock.toml")
GATEWAYS = ("us101", "i280", "bay_bridge")


def two_way(a, b, kind):
    return [(a, b, kind), (b, a, kind)]


def scenario(system: MilestoneSystem):
    """Apply one event every five seconds, independent of the polling interval."""
    system.roads_changed(Connectivity(GATEWAYS, []))
    yield "Three highway stubs"
    system.population_changed(1)
    yield "A resident moves in"
    approaches = two_way("us101", "junction", "freeway")
    streets = approaches + two_way("junction", "bay_bridge", "surface")
    system.roads_changed(Connectivity(GATEWAYS, streets))
    yield "Surface street to the Bay Bridge"
    system.export_completed()
    yield "First shipment leaves the city"
    bypass = streets + two_way("junction", "bay_bridge", "freeway")
    system.roads_changed(Connectivity(GATEWAYS, bypass))
    yield "Freeway bypass opens"
    system.population_changed(10_000)
    yield "Population reaches 10,000"
    system.roads_changed(
        Connectivity(GATEWAYS, bypass + two_way("i280", "junction", "ramp"))
    )
    yield "I-280 ramps open"
    system.project_completed("bay_bridge_upgrade_1")
    yield "Bay Bridge widened"
    system.project_completed("golden_gate_bridge")
    yield "Golden Gate Bridge completed"
    system.population_changed(1_000_000)
    yield "Population reaches one million"


def play(system: MilestoneSystem) -> None:
    def check():
        second = system.next_check
        start = perf_counter_ns()
        result = system.advance(second)
        if result is None:
            raise RuntimeError("Milestone check skipped at its scheduled time")
        elapsed_us = (perf_counter_ns() - start) / 1000
        print(
            f"{second:>4}s  Checked {len(result.checked)} rules in {elapsed_us:.1f} us"
        )
        for rule in result.unlocked:
            print(f"       + {rule.name}  [{rule.id}]")

    for index, event in enumerate(scenario(system)):
        print(f"{index * 5 + 1:>4}s  {event}")
        while system.next_check <= (index + 1) * 5:
            check()
    check()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--catalog", action="store_true", help="List the rule language and scenario IDs"
    )
    parser.add_argument(
        "--base", type=Path, default=STOCK, help="Replace the stock pack"
    )
    parser.add_argument(
        "--mod", action="append", type=Path, default=[], help="Add a TOML pack"
    )
    parser.add_argument(
        "--interval", type=int, default=5, help="Simulated seconds between checks"
    )
    args = parser.parse_args()
    if args.catalog:
        print(*catalog(), sep="\n")
        print("Gateways:", ", ".join(GATEWAYS))
        print("Projects: bay_bridge_upgrade_1, golden_gate_bridge")
        return
    try:
        system = MilestoneSystem([args.base, *args.mod], interval_seconds=args.interval)
    except (OSError, ValueError) as error:
        parser.error(str(error))
    play(system)


if __name__ == "__main__":
    main()
