"""Immutable topology with lazily cached reciprocal gateway connectivity."""

from collections.abc import Iterable
from dataclasses import dataclass
from functools import cached_property
from itertools import combinations

MODES = ("road", "freeway")
_KINDS = frozenset(("freeway", "ramp", "surface"))


def _node(value: str) -> None:
    if not isinstance(value, str):
        raise TypeError("node identifiers must be strings")
    if not value.strip():
        raise ValueError("node identifiers must not be empty")


@dataclass(frozen=True, init=False)
class Connectivity:
    """Cache gateway pairs with legal paths in both directions.

    Gateways terminate paths: reaching one never permits continuing through it
    to another gateway. Each mode is computed on its first query and reused.
    Rebuild this object whenever the topology changes.
    """

    gateways: tuple[str, ...]
    links: tuple[tuple[str, str, str], ...]

    def __init__(
        self,
        gateways: Iterable[str],
        links: Iterable[tuple[str, str, str]],
    ) -> None:
        if isinstance(gateways, (str, bytes)):
            raise TypeError("gateways must be an iterable of node identifiers")
        gateway_tuple = tuple(gateways)
        for gateway in gateway_tuple:
            _node(gateway)
        if len(set(gateway_tuple)) != len(gateway_tuple):
            raise ValueError("gateways must be distinct")

        normalized_links = []
        for link in links:
            if not isinstance(link, (tuple, list)) or len(link) != 3:
                raise ValueError("each link must be a (source, target, kind) triple")
            source, target, kind = link
            _node(source)
            _node(target)
            if not isinstance(kind, str) or kind not in _KINDS:
                raise ValueError("link kind must be freeway, ramp, or surface")
            normalized_links.append((source, target, kind))

        object.__setattr__(self, "gateways", gateway_tuple)
        object.__setattr__(self, "links", tuple(normalized_links))

    @cached_property
    def _road(self) -> frozenset[frozenset[str]]:
        return self._precompute("road")

    @cached_property
    def _freeway(self) -> frozenset[frozenset[str]]:
        return self._precompute("freeway")

    def _precompute(self, mode: str) -> frozenset[frozenset[str]]:
        adjacency: dict[str, set[str]] = {}
        for source, target, kind in self.links:
            if mode == "road" or kind != "surface":
                adjacency.setdefault(source, set()).add(target)

        gateways = set(self.gateways)
        reachable: dict[str, set[str]] = {}
        for source in self.gateways:
            reached: set[str] = set()
            seen = {source}
            pending = list(adjacency.get(source, ()))
            while pending:
                node = pending.pop()
                if node in seen:
                    continue
                seen.add(node)
                if node in gateways:
                    reached.add(node)
                else:
                    pending.extend(adjacency.get(node, ()))
            reachable[source] = reached
        return frozenset(
            frozenset((source, target))
            for source, target in combinations(self.gateways, 2)
            if target in reachable[source] and source in reachable[target]
        )

    def _pairs(self, mode: str) -> frozenset[frozenset[str]]:
        if not isinstance(mode, str) or mode not in MODES:
            raise ValueError("mode must be road or freeway")
        return self._road if mode == "road" else self._freeway

    def connected(self, source: str, target: str, mode: str) -> bool:
        """Whether two distinct gateways have paths in both directions."""
        pairs = self._pairs(mode)
        _node(source)
        _node(target)
        return source != target and frozenset((source, target)) in pairs

    def any_connected(self, mode: str) -> bool:
        """Whether at least one distinct gateway pair is reciprocal."""
        return bool(self._pairs(mode))

    def all_connected(self, mode: str) -> bool:
        """Whether every distinct pair is reciprocal (requires two gateways)."""
        pairs = self._pairs(mode)
        count = len(self.gateways)
        return count >= 2 and len(pairs) == count * (count - 1) // 2
