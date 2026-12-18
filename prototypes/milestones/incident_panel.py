"""Map and controls for the two-lane approach experiment."""

from corridor import on_road
from incident import BLOCK_END, BLOCK_START
from inspector import INK, LINE, MUTED, NAVY, PALE, PAPER, TEAL
from motion import STEPS
from traffic import RUN_LENGTH, SECOND_NS

GOLD = "#ffbd4a"
RUST = "#af4128"
MINT = "#84e4c0"


def display_pose(app, body):
    """Interpolate between the same two samples as the JSON playtest trace."""
    progress = app.clock.progress_ns * STEPS / SECOND_NS
    if app.final_sample or app.city.tick == RUN_LENGTH:
        progress = STEPS
    following = app.flow.frames[min(STEPS, int(progress) + 1)].bodies
    after = following.get(body.trip.id)
    lateral = getattr(body, "lateral", None)
    if not after:
        return body.front, body.rear, lateral
    fraction = progress - int(progress)
    shift = after[1].speed * fraction
    if lateral is not None:
        lateral += fraction * (after[1].lateral - lateral)
    return body.front + shift, body.rear + shift, lateral


def map_point(distance, lateral):
    return on_road("freeway", distance, None, lateral)


def draw_corridor(app, origin="US-101"):
    path = app.visible_roads()["freeway"]
    for width, color in [(34, PAPER), (30, INK), (24, "#355565")]:
        app.road(path, width, color)
    app.road(path, 1, PAPER, True)
    if app.sample.blocked:
        app.road(
            [map_point(n, 1) for n in range(BLOCK_START, BLOCK_END + 1)], 8, "#f16c44"
        )
    for x, y, name in ((507, 518, origin), (730, 252, "Bridge entry")):
        app.box(x, y, 118, 30, NAVY)
        app.label(x + 59, y + 15, name, 14, PAPER, "bold", "center")
    x, y = map_point((BLOCK_START + BLOCK_END) // 2, 1)
    app.box(x + 21, y + 50, 114, 28, RUST if app.sample.blocked else TEAL)
    app.label(
        x + 78,
        y + 64,
        "Work zone" if app.sample.blocked else "Closure site",
        13,
        PAPER,
        "bold",
        "center",
    )


def draw_traffic(app, header):
    for ident, (road, body) in app.sample.bodies.items():
        front, rear, lateral = display_pose(app, body)
        a, b = on_road(road, rear, None, lateral)
        c, d = on_road(road, front, None, lateral)
        color = GOLD if body.trip.kind == "truck" else PAPER
        for width, fill in ((9, MINT if ident == app.tracked_id else INK), (5, color)):
            app.view.create_line(
                app.px(a),
                app.px(b + header),
                app.px(c),
                app.px(d + header),
                width=app.px(width),
                fill=fill,
                tags="traffic",
            )
        if not body.speed:
            app.view.create_oval(
                app.px(a - 2),
                app.px(b + header - 2),
                app.px(a + 2),
                app.px(b + header + 2),
                fill="#ff5244",
                outline="",
                tags="traffic",
            )


def guidance(app):
    if app.city.tick == RUN_LENGTH:
        if app.matched:
            return "Compare the two runs.\nClose the panel to inspect the road."
        if app.ever_blocked:
            return "Restart with the same traffic.\nAt tick 12, leave both lanes open."
        return "Restart with the same traffic.\nAt tick 12, block the right lane."
    if app.flow.requested:
        if app.clock.paused and app.final_sample and app.city.tick == 36:
            return "Clear the right lane, then resume.\nWatch the queue drain."
        if app.clock.paused:
            return "Resume to watch drivers merge.\nTry slow motion to follow a truck."
        if app.city.tick >= 36:
            return "Clear the lane when ready.\nWatch the queue drain."
        return "Watch the trucks merge left.\nClear the lane at the tick 36 pause."
    if app.ever_blocked or app.sample.blocked:
        return (
            "Resume to clear the lane."
            if app.clock.paused and app.sample.blocked
            else "Watch both lanes recover."
        )
    if app.city.tick < 12:
        if not app.city.tick and app.clock.paused:
            return "Press Space to start.\nThe demo pauses at tick 12."
        return "Both lanes are open.\nThe demo pauses at tick 12."
    if app.clock.paused and app.final_sample and app.city.tick == 12:
        if app.baseline and app.baseline_extra["blocked_ticks"]:
            return "Leave both lanes open this time.\nResume to compare at tick 60."
        return "Block the right lane, then resume.\nOr resume now for an open run."
    return "Both lanes are open.\nWatch traffic through tick 60."


def draw_controls(app):
    app.label(988, 383, "Lane control", 20, INK, "bold")
    app.label(988, 427, guidance(app), 14, MUTED)
    closed = app.flow.requested
    for y, action, text, color in (
        (
            466,
            "toggle_lane",
            "Clear right lane" if closed else "Block right lane",
            TEAL if closed else RUST,
        ),
        (524, "slow", "Return to 1×" if app.slow else "Slow motion   ¼×", NAVY),
    ):
        if app.city.tick == RUN_LENGTH:
            color = MUTED
        else:
            app.hit(988, y, 298, 46, action)
            if app.focus == action:
                color = "#336477"
        app.box(988, y, 298, 46, color)
        app.label(1137, y + 23, text, 16, PAPER, "bold", "center")
    app.box(988, 594, 298, 1, LINE)
    for y, label, value in (
        (620, "Merges completed", app.sample.merges),
        (656, "Stopped vehicle-ticks", f"{app.reading.wait:,.1f}"),
        (
            692,
            "At bridge by tick 36",
            app.at_36
            if app.city.tick > 36 or (app.city.tick == 36 and app.final_sample)
            else "—",
        ),
    ):
        app.label(988, y, label, 14, MUTED)
        app.label(1284, y, str(value), 17, INK, "bold", "e")
    entry = app.sample.bodies.get(app.tracked_id)
    app.box(988, 726, 298, 81, PALE)
    title, detail = "Truck tracker", "Waiting for a truck"
    if entry:
        body = entry[1]
        title = f"Truck #{body.trip.slot}"
        lane = "Right" if body.lateral == 1 else "Left"
        detail = (
            "Merging left"
            if 0 < body.lateral < 1
            else f"{lane} lane   ·   " + ("Moving" if body.speed else "Stopped")
        )
    app.label(1002, 750, title, 16, TEAL, "bold")
    app.label(1002, 781, detail, 14, INK)


def draw_results(app):
    app.hit(25, 130, 392, 385, "overlay")
    app.box(25, 130, 392, 385, PAPER, LINE)
    app.box(25, 130, 392, 43, NAVY)
    app.label(43, 151, "BRIDGE ENTRY  /  TICKS 1–60", 15, PAPER, "bold")
    app.label(380, 151, "Close", 13, PAPER, "bold", "center")
    app.hit(345, 131, 70, 41, "close_inspector")
    for x, name, run in (
        (262, "PREVIOUS", app.baseline_label),
        (361, "CURRENT", app.run_label),
    ):
        app.label(x, 202, name, 12, MUTED, "bold", "center")
        app.label(x, 228, run, 15, TEAL, "bold", "center")
    before, after = app.baseline_extra, app.results()
    for i, (label, key) in enumerate(
        (
            ("Reached by tick 36", "at_36"),
            ("Reached by tick 60", "completed"),
            ("Peak queue", "peak"),
            ("Stopped vehicle-ticks", "wait"),
            ("Merges completed", "merges"),
            ("Ticks blocked", "blocked_ticks"),
        )
    ):
        y = 267 + 34 * i
        if i % 2 == 0:
            app.box(34, y - 17, 374, 34, PALE)
        app.label(43, y, label, 14, INK)
        for x, data in ((262, before), (361, after)):
            value = data[key]
            app.label(
                x,
                y,
                f"{value:,.1f}" if key in ("wait", "blocked_ticks") else str(value),
                15,
                INK,
                "bold",
                "center",
            )
    delta = after["wait"] - before["wait"]
    app.label(
        43,
        483,
        f"Change in waiting time   {delta:+,.1f} vehicle-ticks",
        15,
        TEAL if delta <= 0 else RUST,
        "bold",
    )
