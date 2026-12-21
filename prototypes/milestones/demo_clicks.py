"""Local Tk demo controls only. No global bindings, key events or arbitrary labels."""

import tkinter as tk

from click_labels import ACTIONS, DEMO_NAMES, LABELS
from click_trace import ClickLog

_OWNERS = {
    "native_commute": "p",
    "native_policy": "p",
    "native_trip": "p",
    "native_day": "p",
    "native_peak": "p",
    "native_trace": "p",
    "native_scaling": "p",
    "native_restore": "p",
    "native_corridor": "p",
    "native_demand": "p",
    "native_handoff": "p",
    "stream": "p",
    "coverage": "p",
    "sf": "p",
    "oakland": "p",
    "client": "p",
    "twoway": "p",
    "diversion": "p",
    "intake": "p",
    "passing": "p",
    "loop": "p",
    "native_queue": "p",
    "native_merge": "p",
    "native_weave": "p",
    "native_route": "p",
    "spillback": "p",
    "handoff": "p",
    "weave": "p",
    "busy": "p",
    "shore": "p",
    "fixtures": "p",
    "native": "p",
    "east": "p",
    "choice": "p",
    "diamond": "p",
    "street": "p",
    "day": "p",
    "path": "p",
    "roadworks": "p",
    "demand": "p",
    "crossing": "player",
    "driving": "player",
    "signal": "player",
    "lane": "study",
    "junction": "playback",
    "road": "run",
}
_TIMED = {
    "Peak queue": "peak_queue",
    "Median": "median",
    "Tick": "tick",
    "Closure": "closure",
    "Queue": "queue",
    "Reopen": "reopen",
}


def _label(value):
    """Only return tokens from our closed set. Never send the UI text itself."""
    label = " ".join(value.split())
    if label in LABELS:
        return LABELS[label]
    name, _, number = label.rpartition(" ")
    if number.isdecimal() and name in _TIMED:
        return _TIMED[name]
    return None


def _control(app, demo, x, y, scale):
    for a, b, c, d, command in getattr(app, "buttons", ()):
        if demo == "road":
            c, d = a + c, b + d
        if not (a <= x < c and b <= y < d):
            continue
        if demo == "binding":
            return command if command in ("compare", "faults", "batch") else "button"
        if demo == "native_scaling" and b >= 190:
            return "chart"
        if demo == "path" and a == 22 and c == 830:
            row = (int(b) - 676) // 27
            return (
                ("return", "first", "second", "opposite", "through")[row]
                if 0 <= row < 5
                else "table"
            )
        # Hit-test the active rectangle, including clicks outside its text.
        cx, cy = (a + c) * scale / 2, (b + d) * scale / 2
        for item in reversed(app.view.find_overlapping(cx - 1, cy - 1, cx + 1, cy + 1)):
            if app.view.type(item) == "text":
                name = _label(app.view.itemcget(item, "text"))
                if name:
                    return name
        name = getattr(command, "__name__", "")
        return name if name in ACTIONS else "button"
    return None


def _action(app, demo, event, surface, x, y, scale):
    if event.num != 1:
        return "cancel" if event.num == 3 and demo == "road" else "pointer"
    if surface == "detail":
        return "detail"
    if surface != "main":
        if demo == "street":
            from street_view import parcel_at

            return "parcel" if parcel_at(x, y) else "miss"
        if demo == "path":
            from path_view import gate_at

            gate = gate_at(x, y)
            return ("entry" if gate.endswith("_in") else "exit") if gate else "miss"
        return "map"
    if demo in ("bridge", "incident", "warning"):
        key = app.target(event)
        if isinstance(key, str) and key.startswith("inspect:"):
            return "inspect"
        return key if key in ACTIONS else "control" if key else "miss"
    if demo in ("binding", "driving", "policy", "connected", "adoption", "replay") and (
        getattr(app, "future", None) is not None
        or getattr(app, "busy", None) is not None
    ):
        return "busy"
    if demo == "native_demand" and getattr(app, "pending", None) is not None:
        return "busy"
    control = _control(app, demo, x, y, scale)
    if control:
        return control
    if demo == "native_trip" and app.target(event):
        return "chart"
    if demo in ("adoption", "connected", "policy", "replay"):
        return "control" if 16 <= y <= 52 else "table"
    if demo == "road":
        return "road"
    if demo == "signal" and 60 <= x < 876 and 480 <= y < 553:
        return "scrub"
    if demo in ("path", "signal", "crossing", "demand", "driving", "roadworks"):
        return "chart" if demo == "path" and app.target(event) else "pointer"
    return "miss"


def _snapshot(app, demo, initial_run):
    """Post-click display, including a just-created run, even after trace close."""
    player = getattr(app, _OWNERS.get(demo, ""), None)
    owner = player if player is not None else app
    trace = getattr(owner, "trace", None)
    run_id = getattr(trace, "run_id", initial_run)
    state = {}

    def take(field, value):
        if isinstance(value, int) and 0 <= value <= 1_000_000_000:
            state[field] = int(value)

    take("seed", getattr(app, "seed", None))
    take("speed", getattr(app, "speed", None))
    for attr in ("tick", "slot", "running", "complete", "applied"):
        take(attr, getattr(owner, attr, None))
    if demo in ("incident", "bridge", "warning"):
        take("tick", app.city.tick)
    if demo == "day":
        take("west", owner.west)
        take("east", owner.east)
        take("direction", int(owner.direction == "east"))
        take("period", ("am", "pm", "day").index(owner.period))
    if demo == "east":
        state.update(owner.payload()["east"])
        state.update(owner.proof)
    if demo == "busy":
        state = owner.payload()["busy"]
    if demo == "weave":
        state = owner.payload()["weave"]
    if demo == "client":
        state = owner.payload()["client"]
    if demo in ("sf", "oakland"):
        state = owner.payload()[demo]
    if demo == "twoway":
        state = owner.payload()["twoway"]
    if demo == "diversion":
        state = owner.payload()["diversion"]
    if demo == "passing":
        state = owner.payload()["passing"]
    if demo == "handoff":
        state = owner.payload()["handoff"]
    if demo in (
        "native_route",
        "spillback",
        "coverage",
        "stream",
        "native_handoff",
        "native_commute",
        "native_policy",
        "native_trip",
        "native_day",
        "native_peak",
        "native_trace",
        "native_scaling",
        "native_restore",
        "native_corridor",
        "native_demand",
    ):
        state = owner.payload()[demo]
    if demo == "native_weave":
        state = owner.payload()["native_weave"]
    if demo == "native_merge":
        state = owner.payload()["native_merge"]
    if demo == "native_queue":
        state = owner.payload()["native_queue"]
    if demo == "loop":
        state = owner.payload()["loop"]
    if demo == "native":
        state = owner.payload()["native_lab"]
    if demo == "shore":
        state = owner.payload()["shore"]
    if demo == "intake":
        state = owner.payload()["intake"]
    if demo == "fixtures":
        state = owner.payload()["fixtures"]
    if demo == "choice":
        from choice_telemetry import safe_fields

        state.update(owner.payload()["choice"])
        state.update(safe_fields(owner.proof))
    if demo == "diamond":
        take("preview", int(owner.pending))
        for field in ("queued", "unserved", "detours"):
            take(field, owner.current["counts"].get(field))
    if demo == "path":
        state.update(
            side=app.study.side,
            bypass=int(app.study.bypass),
            preview=int(app.pending is not None),
        )
    if demo == "street":
        from street_catalog import PARCELS

        s = app.editor.shown
        group = s.groups["all"]["plan"]
        state.update(
            plan=s.key,
            bypass=int(s.bypass),
            preview=int(app.editor.pending is not None),
            removed=s.removed,
            affected=s.affected,
            slot=app.slot,
            unserved=group["unserved"],
            detours=group["detours"],
        )
        # One-based lot on each side, or zero on deselection.
        state["parcel"] = 0
        for i, parcel in enumerate(PARCELS):
            if app.parcel == parcel.id:
                state["parcel"] = i % 7 + 1
                state["side"] = "north" if parcel.lot[1] < 0 else "south"
                break
    return run_id, state


def install(window, trace, enabled):
    """Bracket each demo press with two private bindtags, without replacing handlers."""
    demo = DEMO_NAMES.get(type(window).__name__)
    if not demo or trace.path is None:
        return
    root = window.root
    writer = ClickLog(trace.path.parent, trace.session_id)
    before = "CitiesPress" + trace.session_id
    after = "CitiesResult" + trace.session_id
    pending = []

    def begin(event):
        if event.num not in (1, 2, 3):
            return
        try:
            if not enabled():
                return
            widget = event.widget
            scale = getattr(window, "scale", 1)
            if widget is window.view:
                surface = "main"
            elif widget.winfo_toplevel() is not root:
                surface, scale = "detail", 1
            elif demo == "driving" and widget in window.scenes:
                surface = "left" if widget is window.scenes[0] else "right"
            else:
                surface = "map"
            x, y = event.x / scale, event.y / scale
            if (
                0 <= x <= 8192
                and 0 <= y <= 8192
                and event.x < widget.winfo_width()
                and event.y < widget.winfo_height()
            ):
                try:
                    action = _action(window, demo, event, surface, x, y, scale)
                except (
                    AttributeError,
                    ValueError,
                    TypeError,
                    IndexError,
                    KeyError,
                    tk.TclError,
                ):
                    action = "pointer"
                # Some native handlers consume an event before its trailing tag.
                if len(pending) >= 8:
                    pending.pop(0)
                pending.append(
                    (
                        event.serial,
                        widget,
                        event.num,
                        round(x),
                        round(y),
                        surface,
                        action,
                    )
                )
        except (
            AttributeError,
            ValueError,
            TypeError,
            IndexError,
            KeyError,
            OSError,
            tk.TclError,
        ):
            return

    def end(event):
        if not pending or pending[-1][:3] != (event.serial, event.widget, event.num):
            return
        _, _, button, x, y, surface, action = pending.pop()
        try:
            if enabled():
                run_id, state = _snapshot(window, demo, trace.run_id)
                writer.emit(
                    run_id=run_id,
                    demo=demo,
                    surface=surface,
                    button=button,
                    x=x,
                    y=y,
                    action=action,
                    state=state,
                )
        except (
            AttributeError,
            ValueError,
            TypeError,
            IndexError,
            KeyError,
            OSError,
            tk.TclError,
        ):
            return

    def tag(widget):
        tags = widget.bindtags()
        if before not in tags:
            # Capture after the widget's own control handler and before Tk class
            # handlers (e.g. a Treeview or Scrollbar) can consume the event.
            widget.bindtags((before, tags[0], after, *tags[1:]))

    def setup():
        # Child map canvases can be constructed after start_for_window returns.
        if root.winfo_exists():
            tag(window.view)
            for widget in window.view.winfo_children():
                if isinstance(widget, tk.Canvas):
                    tag(widget)

    def cleanup(event):
        if event.widget is root:
            # Python 3.15 unbind_class also releases the registered Tcl command.
            for token in (before, after):
                root.unbind_class(token, "<ButtonPress>")

    root.bind_class(before, "<ButtonPress>", begin)
    root.bind_class(after, "<ButtonPress>", end)
    root.bind("<Destroy>", cleanup, add="+")
    # A policy trip list is a separate, explicit child of this demo.
    root.playtest_tag = tag
    root.after_idle(setup)
