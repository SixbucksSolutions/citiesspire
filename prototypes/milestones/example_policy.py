"""Example plug-in for a city trying to limit diversions onto a side street.

Only the public detour contract is needed. See ../../docs/modding.md.
"""

from dataclasses import dataclass

from detour import Decision, Observation


@dataclass(frozen=True)
class SurfaceLimit:
    """Divert only when at most this many vehicles already use the side street."""

    maximum: int = 0

    def __call__(self, observation: Observation) -> Decision:
        if not observation.known_blocked:
            return Decision("freeway", "No blockage reported before the fork")
        count = observation.surface_count
        if count > self.maximum:
            return Decision(
                "freeway", f"Surface count {count} exceeds limit {self.maximum}"
            )
        return Decision("surface", f"Surface count {count} within limit {self.maximum}")
