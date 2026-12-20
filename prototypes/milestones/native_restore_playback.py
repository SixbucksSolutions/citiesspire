"""Navigate the verified native branches without editing recorded traffic."""

from native_case_playback import NativePlayback
from native_restore_study import AFTER, GATE, checkpoint_path
from native_restore_telemetry import safe_fields


class Playback(NativePlayback):
    namespace = "native_restore"
    fields = staticmethod(safe_fields)

    def _restart(self, selection=None):
        self.study.mode = "clean"
        self.disk = {}
        self._start_at(AFTER, None)
        if self.trace.turn_path is not None:
            try:
                with checkpoint_path(self.trace.turn_path).open("xb") as f:
                    f.write(self.study.checkpoint)
            except OSError as error:
                self.trace.turn_error = type(error).__name__

    def payload(self):
        self.study.slot = 101 if self.step < 979 else 0
        info = super().payload()
        info[self.namespace].update(self.disk)
        return info

    def verified(self, result):
        # The branch comparison remains separate from the last check
        # of the saved files, including the click recorded after this call.
        super().verified(result)
        self.disk = safe_fields(
            {"verified": True, **{k: result[k] for k in ("matched", "total", "passed")}}
        )

    def preview(self):
        self.study.mode = "delayed"
        super().seek(GATE)

    def seek(self, step):
        self.study.mode = "clean"
        super().seek(step)

    def play(self):
        self.study.mode = "clean"
        super().play()
