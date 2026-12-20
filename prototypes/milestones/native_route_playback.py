"""Immutable native route recording with bounded playback and fresh selections."""

from native_case_playback import NativePlayback
from native_route_telemetry import MODES, safe_fields


class Playback(NativePlayback):
    namespace = "native_route"
    fields = staticmethod(safe_fields)

    def select(self, mode, late):
        if type(mode) is not str or mode not in MODES or type(late) is not bool:
            raise ValueError(
                "Expected original, detour or isolated mode and boolean late"
            )
        self._restart((mode, late))
