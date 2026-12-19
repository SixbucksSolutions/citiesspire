"""A city owns one milestone consumer, driven by simulation time."""

from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import TypedDict

from roads import Connectivity
from rules import COUNTERS, Milestone, load_packs


@dataclass(frozen=True)
class Sweep:
    checked: tuple[str, ...]
    unlocked: tuple[Milestone, ...]


class _Facts(TypedDict):
    population: int
    peak_population: int
    exports: int
    roads: Connectivity
    projects: set[str]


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
        self._facts: _Facts = {
            "population": 0,
            "peak_population": 0,
            "exports": 0,
            "roads": Connectivity((), ()),
            "projects": set(),
        }
        # Check the initial state too, including conditions such as zero population.
        self._changed = set(self._facts)

    def export_state(self) -> dict:
        """Export consumer state; rule code and road topology stay with the caller."""
        return {
            "version": 1,
            "interval": self._interval,
            "rules": {key: self._rules[key].when for key in sorted(self._rules)},
            "next_check": self.next_check,
            "watchers": {
                topic: sorted(self._watchers[topic]) for topic in sorted(self._facts)
            },
            "changed": sorted(self._changed),
            "counters": {key: self._facts[key] for key in COUNTERS},
            "projects": sorted(self._facts["projects"]),
        }

    def restore_state(self, state) -> None:
        """Restore into identical initialized packs, roads and polling interval."""
        configured = self.export_state()
        if (
            not isinstance(state, dict)
            or set(state) != set(configured)
            or type(state["version"]) is not int
            or state["version"] != 1
            or state["interval"] != self._interval
            or state["rules"] != configured["rules"]
        ):
            raise ValueError("incompatible milestone checkpoint")

        def names(value, allowed=None):
            if (
                not isinstance(value, list)
                or any(type(key) is not str or not key.strip() for key in value)
                or len(set(value)) != len(value)
            ):
                raise ValueError("invalid milestone names")
            result = set(value)
            if allowed is not None and not result <= allowed:
                raise ValueError("unknown milestone names")
            return result

        if type(state["next_check"]) is not int or state["next_check"] < self._interval:
            raise ValueError("invalid next milestone check")
        counters = state["counters"]
        if (
            not isinstance(counters, dict)
            or set(counters) != set(COUNTERS)
            or any(type(value) is not int or value < 0 for value in counters.values())
        ):
            raise ValueError("invalid milestone counters")
        if counters["peak_population"] < counters["population"]:
            raise ValueError("invalid population peak")
        watchers = state["watchers"]
        if not isinstance(watchers, dict) or set(watchers) != set(self._facts):
            raise ValueError("invalid watcher topics")
        restored = defaultdict(set)
        for topic, entries in watchers.items():
            restored[topic] = names(
                entries,
                {rule.id for rule in self._rules.values() if topic in rule.topics},
            )
        for rule in self._rules.values():
            membership = {rule.id in restored[topic] for topic in rule.topics}
            if len(membership) > 1:
                raise ValueError("partially removed milestone watcher")
        changed = names(state["changed"], set(self._facts))
        projects = names(state["projects"])
        self.next_check = state["next_check"]
        self._watchers, self._changed = restored, changed
        self._facts.update(counters)
        self._facts["projects"] = projects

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
