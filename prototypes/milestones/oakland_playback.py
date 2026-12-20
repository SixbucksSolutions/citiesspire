"""Oakland navigation shares the immutable SF connection playback lifecycle."""

from oakland_telemetry import safe_fields
from sf_playback import Playback as ConnectionPlayback


class Playback(ConnectionPlayback):
    demo = "oakland"
    initial_index = 4
    maximum_index = 15
    fields = staticmethod(safe_fields)
