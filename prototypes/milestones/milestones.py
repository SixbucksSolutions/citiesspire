"""A city owns one milestone consumer, driven by simulation time."""

from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from roads import Connectivity
from rules import COUNTERS, Milestone, load_packs


@dataclass(frozen=True)
class Sweep:
    checked: tuple[str, ...]
    unlocked: tuple[Milestone, ...]


class MilestoneSystem:
    def __init__(self, packs: Iterable[Path], *, interval_seconds: int = 5):
        if type(interval_seconds) is not int or interval_seconds <= 0:
            raise ValueError("interval_seconds must be a positive integer")
        self._interval = interval_seconds
        self.next_check = interval_seconds
        self._rules = load_packs(packs)
        self._watchers = defaultdict(set)
        for rule in self._rules.values():
            for topic in rule.topics:
                self._watchers[topic].add(rule.id)
        self._facts = dict.fromkeys(COUNTERS, 0)
        self._facts.update(roads=Connectivity((), ()), projects=set())
        # Check the initial state too, including conditions such as zero population.
        self._changed = set(self._facts)

    def population_changed(self, residents: int) -> None:
        if type(residents) is not int or residents < 0:
            raise ValueError("residents must be a nonnegative integer")
        if residents != self._facts["population"]:
            self._facts["population"] = residents
            self._changed.add("population")
        if residents > self._facts["peak_population"]:
            self._facts["peak_population"] = residents
            self._changed.add("peak_population")

    def export_completed(self) -> None:
        self._facts["exports"] += 1
        self._changed.add("exports")

    def project_completed(self, project: str) -> None:
        if project not in self._facts["projects"]:
            self._facts["projects"].add(project)
            self._changed.add("projects")

    def roads_changed(self, network: Connectivity) -> None:
        # Multiple edits replace the pending snapshot before any graph traversal.
        self._facts["roads"] = network
        self._changed.add("roads")

    def advance(self, simulation_second: int) -> Sweep | None:
        """Return one batch of unlock events when due. Never replay missed polls."""
        if simulation_second < self.next_check:
            return None

        pending = set()
        for topic in self._changed:
            pending.update(self._watchers[topic])
        checked = tuple(sorted(pending))
        unlocked = tuple(
            self._rules[key] for key in checked if self._rules[key].matches(self._facts)
        )
        for rule in unlocked:
            for topic in rule.topics:
                self._watchers[topic].remove(rule.id)
        self._changed.clear()
        self.next_check = simulation_second + self._interval
        return Sweep(checked, unlocked)
