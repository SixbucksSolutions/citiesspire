"""Independent path restriction prototype inspired by Wazeopedia Australia.

Concept: Junction Boxes, https://www.waze.com/discuss/t/junction-boxes/375456.
No upstream code is used. Costs are illustrative ticks, with one lane per link.
Edits retain rules verbatim: inspect_rules reports stale rules; routing ignores
those broken rules rather than turning them into broader link closures.
"""

from dataclasses import dataclass
from heapq import heappop, heappush
from itertools import pairwise

from sim_identity import entity_id

type Path = tuple[str, ...]


@dataclass(frozen=True)
class Link:
    key: str
    start: str
    end: str
    ticks: int
    capacity: int
    lane: int = 1

    @property
    def id(self) -> str:
        return entity_id(0, "road-segment", self.key, world="path-junctions")


LINKS: dict[str, Link] = {
    key: Link(key, start, end, ticks, capacity)
    for key, start, end, ticks, capacity in (
        ("s_in", "S", "B", 5, 8),
        ("n_out", "B", "N", 5, 8),
        ("n_in", "N", "A", 5, 8),
        ("s_out", "A", "S", 5, 8),
        ("e_in", "E", "B", 8, 12),
        ("w_out", "A", "W", 8, 12),
        ("w_in", "W", "A", 8, 12),
        ("e_out", "B", "E", 8, 12),
        ("ba", "B", "A", 4, 3),
        ("ab", "A", "B", 4, 3),
        ("west_loop", "A", "A", 16, 12),
        ("east_loop", "B", "B", 16, 12),
    )
}
MOVES: dict[str, tuple[str, ...]] = {
    "s_in": ("ba", "n_out"),
    "n_in": ("ab", "s_out"),
    "e_in": ("ba",),
    "w_in": ("ab",),
    "ba": ("s_out", "w_out", "west_loop"),
    "ab": ("n_out", "e_out", "east_loop"),
    "west_loop": ("s_out",),
    "east_loop": ("n_out",),
}
SOUTH: Path = ("s_in", "ba", "s_out")
NORTH: Path = ("n_in", "ab", "n_out")


@dataclass(frozen=True)
class RuleInspection:
    path: Path
    valid: bool
    reason: str


class Network:
    """Editable graph; callers may remove links or replace allowed turn tuples.

    Use inspect_rules after every edit. No graph mutation is done by inspection.
    Rule sequences require at least two directed segments, all on lane one.
    """

    def __init__(
        self,
        links: dict[str, Link] | None = None,
        moves: dict[str, tuple[str, ...]] | None = None,
    ) -> None:
        self.links = dict(LINKS if links is None else links)
        self.moves = dict(MOVES if moves is None else moves)

    def _issue(self, path: Path) -> str:
        if not path:
            return "empty path"
        for key in path:
            link = self.links.get(key)
            if link is None:
                return f"missing segment: {key}"
            if link.lane != 1 or link.ticks <= 0 or link.capacity <= 0:
                return f"invalid lane or segment dimensions: {key}"
        for left, right in pairwise(path):
            if self.links[left].end != self.links[right].start:
                return f"disconnected segments: {left}, {right}"
            if right not in self.moves.get(left, ()):
                return f"unavailable turn: {left}, {right}"
        return ""

    def inspect_rules(self, bans: tuple[Path, ...]) -> tuple[RuleInspection, ...]:
        results = []
        for path in bans:
            reason = self._issue(path) if len(path) >= 2 else "need two segments"
            results.append(RuleInspection(path, not reason, reason))
        return tuple(results)

    def _active(self, bans: tuple[Path, ...]) -> tuple[Path, ...]:
        return tuple(rule.path for rule in self.inspect_rules(bans) if rule.valid)

    @staticmethod
    def _banned(path: Path, bans: tuple[Path, ...]) -> bool:
        return any(
            path[index : index + len(ban)] == ban
            for ban in bans
            for index in range(len(path) - len(ban) + 1)
        )

    def legal(self, path: Path, bans: tuple[Path, ...] = ()) -> bool:
        return not self._issue(path) and not self._banned(path, self._active(bans))

    def route(
        self,
        entry: str,
        exit: str,
        bans: tuple[Path, ...] = (),
        *,
        history: Path = (),
    ) -> Path | None:
        """Minimum tick route, lexical tie break, retaining traversed history.

        Search state includes the longest relevant restriction suffix. This
        supports overlapping bans and revisiting a segment with different history.
        Returned path starts at entry; it does not repeat history.
        """
        active = self._active(bans)
        prefix = history + (entry,)
        if (
            exit not in self.links
            or self._issue(prefix)
            or self._banned(prefix, active)
        ):
            return None
        width = max((len(ban) - 1 for ban in active), default=0)

        def suffix(path: Path) -> Path:
            return path[-width:] if width else ()

        queue: list[tuple[int, Path, Path]] = [
            (self.links[entry].ticks, (entry,), suffix(prefix))
        ]
        seen: set[tuple[str, Path]] = set()
        while queue:
            cost, path, tail = heappop(queue)
            last = path[-1]
            state = (last, tail)
            if state in seen:
                continue
            seen.add(state)
            if last == exit:
                return path
            for key in sorted(self.moves.get(last, ())):
                if self._issue((last, key)) or self._banned(tail + (key,), active):
                    continue
                heappush(
                    queue,
                    (
                        cost + self.links[key].ticks,
                        path + (key,),
                        suffix(tail + (key,)),
                    ),
                )
        return None

    def paths(self, entry: str, exit: str) -> tuple[Path, ...]:
        """Preview simple legal paths in tick-cost then lexical order.

        Cyclic walks are intentionally excluded from this finite preview;
        route itself permits cycles where required by restriction history.
        """
        if self._issue((entry,)) or exit not in self.links:
            return ()
        found: list[Path] = []
        pending: list[Path] = [(entry,)]
        while pending:
            path = pending.pop()
            if path[-1] == exit:
                found.append(path)
                continue
            for key in sorted(self.moves.get(path[-1], ())):
                if key not in path and not self._issue((path[-1], key)):
                    pending.append(path + (key,))
        return tuple(
            sorted(
                found, key=lambda path: (sum(self.links[k].ticks for k in path), path)
            )
        )
