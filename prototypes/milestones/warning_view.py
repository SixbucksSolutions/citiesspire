"""Map annotations and matched warning results for the last-exit experiment."""

from corridor import on_road
from incident_panel import display_pose
from inspector import INK, LINE, MUTED, NAVY, PALE, PAPER, TEAL
from traffic import RUN_LENGTH
from warning import EARLY_TICK, FORK_TICK, LATE_TICK

BLUE = "#1958b7"
COPPER = "#a14b23"
ROUTES = (("surface", "Surface road", TEAL), ("freeway", "Freeway", COPPER))


def draw_route(app):
    path = app.visible_roads()["surface"]
    for width, color in ((18, PAPER), (15, INK), (10, TEAL)):
        app.road(path, width, color)
    app.road(path, 1, PAPER, True)
    app.box(437, 373, 113, 28, TEAL)
    app.label(493, 387, "Surface road", 13, PAPER, "bold", "center")


def draw_marker(app, header):
    if app.tracked_id not in app.sample.bodies:
        return
    road, body = app.sample.bodies[app.tracked_id]
    front, rear, lateral = display_pose(app, body)
    x, y = on_road(road, (front + rear) / 2, None, lateral)
    y += header
    offset = -55 if road == "surface" else 55
    cx, cy = x + offset, y - 25
    for width, color in ((5, PAPER), (3, BLUE)):
        app.view.create_line(
            app.px(x),
            app.px(y),
            app.px(cx),
            app.px(cy),
            fill=color,
            width=app.px(width),
            tags="traffic",
        )
    for px, py, radius in ((x, y, 7), (cx, cy, 18)):
        app.view.create_oval(
            *map(app.px, (px - radius, py - radius, px + radius, py + radius)),
            fill=BLUE,
            outline=PAPER,
            width=2,
            tags="traffic",
        )
    app.view.create_text(
        app.px(cx),
        app.px(cy),
        text=f"#{app.flow.target_slot}",
        font=("Segoe UI", -app.px(12), "bold"),
        fill=PAPER,
        tags="traffic",
    )


def draw_queues(app):
    for i, (key, name, color) in enumerate(ROUTES):
        x = 24 + 462 * i
        r = app.reading.roads[key]
        app.box(x, 625, 450, 181, PAPER, LINE)
        app.box(x, 625, 450, 4, color)
        app.label(x + 19, 656, name, 19, color, "bold")
        app.label(x + 428, 656, "Inspect  ›", 14, TEAL, "bold", "e")
        app.hit(x, 625, 450, 181, f"inspect:{key}")
        if app.matched:
            for dx, text in (
                (19, "Timing"),
                (141, "Peak queue"),
                (285, "Wait · vehicle-ticks"),
            ):
                app.label(x + dx, 693, text, 13, MUTED)
            for y, trip, reading in (
                (728, app.reference, app.baseline),
                (767, app.results(), app.reading),
            ):
                app.label(x + 19, y, trip["timing"], 16, INK, "bold")
                app.label(x + 141, y, str(trip["queue_peaks"][key]), 18, INK, "bold")
                app.label(x + 285, y, f"{reading.roads[key].wait:.2f}", 18, INK, "bold")
            continue
        for dx, title, value in (
            (19, "Stopped", r.stopped),
            (144, "On road", r.onmap),
            (266, "Wait · vehicle-ticks", f"{r.wait:.1f}"),
        ):
            app.label(x + dx, 701, str(value), 26, INK, "bold")
            app.label(x + dx, 732, title, 13, MUTED)
        app.box(x + 19, 754, 410, 1, LINE)
        app.label(x + 19, 778, "Reached bridge", 13, MUTED)
        app.label(x + 428, 778, str(r.completed), 17, INK, "bold", "e")


def draw_tools(app):
    tick = app.city.tick
    app.label(
        988,
        386,
        "Timing locked" if app.locked else "Send traffic warning",
        20,
        INK,
        "bold",
    )
    if tick == RUN_LENGTH:
        prompt = (
            "Restart to try the other timing."
            if not app.matched
            else "Compare arrivals and both queues."
        )
    elif not app.locked:
        prompt = (
            "Confirm your choice with Space."
            if tick == EARLY_TICK
            else f"Pick a time. Space starts the run.\nCheck traffic at tick {EARLY_TICK}."
            if app.clock.paused and not tick
            else f"The driver reaches the fork at tick {FORK_TICK}.\nTiming locks after tick {EARLY_TICK}."
        )
    elif tick == LATE_TICK and app.clock.paused:
        prompt = (
            "Find the blue marker on the map.\nResume to see when the driver arrives."
        )
    elif app.trip_summary(displayed=True)["bridge_tick"] is not None:
        prompt = "Driver arrived. Watch the queues.\nRestart after tick 60 to compare."
    elif app.flow.report_tick is None:
        prompt = "Report scheduled after the fork."
    else:
        prompt = "Follow the blue marker to the bridge."
    app.label(988, 428, prompt, 14, MUTED)
    for i, (label, when, t) in enumerate(
        (
            ("Early", "Before the fork", EARLY_TICK),
            ("Late", "After the fork", LATE_TICK),
        )
    ):
        y = 466 + i * 66
        active = app.run_label == label
        action = not app.locked
        app.box(
            988,
            y,
            298,
            56,
            TEAL if active else PALE,
            TEAL if active or (action and app.focus == label) else LINE,
        )
        app.label(1001, y + 17, label, 16, PAPER if active else INK, "bold")
        app.label(1001, y + 38, when, 13, PAPER if active else MUTED)
        app.label(1271, y + 27, f"Tick {t}", 14, PAPER if active else INK, "bold", "e")
        if action:
            app.hit(988, y, 298, 56, label)
    app.label(988, 632, "Freeway incident", 18, INK, "bold")
    status = (
        "Right lane blocked"
        if app.sample.blocked
        else "Closure pending"
        if app.flow.requested
        else "Both lanes open"
    )
    app.label(988, 667, status, 15, COPPER if app.sample.blocked else TEAL, "bold")
    app.label(
        988,
        700,
        "Closure requested after tick 12.\nRight lane reopens after tick 36.",
        14,
        MUTED,
    )
    app.box(988, 752, 298, 49, NAVY)
    show_road = app.selected_road is None
    app.label(
        1137,
        776,
        "Inspect freeway"
        if show_road
        else "Compare runs"
        if app.matched
        else "View driver",
        15,
        PAPER,
        "bold",
        "center",
    )
    app.hit(988, 752, 298, 49, "inspect:freeway" if show_road else "close_inspector")


def travel(trip):
    ticks = trip["travel_ticks"]
    return f"{ticks:.2f}" if ticks is not None else "—"


def draw_report(app):
    current = app.trip_summary(displayed=True)
    compare = app.matched
    app.box(26, 96, 382, 382, PAPER, LINE)
    app.hit(26, 96, 382, 382, "overlay")
    app.box(26, 96, 382, 49, NAVY)
    app.label(45, 120, f"DRIVER  #{app.flow.target_slot}", 16, PAPER, "bold")
    app.label(
        390, 120, "MATCHED RUNS" if compare else "LIVE TRIP", 12, "#84e4c0", "bold", "e"
    )
    pairs = [(353, current)]
    if compare:
        pairs.insert(0, (239, app.reference))
    app.label(45, 174, "Report timing", 14, MUTED)
    for x, trip in pairs:
        app.label(x, 174, trip["timing"], 16, BLUE, "bold", "center")
    for i, (field, desc) in enumerate(
        (
            ("report_tick", "Report received"),
            ("fork_tick", "At last exit"),
            ("route", "Route"),
            ("bridge_tick", "Bridge entry"),
            ("travel_ticks", "Trip time · ticks"),
        )
    ):
        y = 217 + 39 * i
        if i % 2 == 0:
            app.box(35, y - 19, 364, 38, PALE)
        app.label(45, y, desc, 14, INK)
        for x, trip in pairs:
            value = (
                travel(trip)
                if field == "travel_ticks"
                else str(trip[field] or "—").capitalize()
            )
            app.label(x, y, value, 15, INK, "bold", "center")
    if compare:
        a, b = app.reference, current
        if a["travel_ticks"] is None or b["travel_ticks"] is None:
            msg = "A trip was unfinished at tick 60."
        elif a["timing"] == b["timing"]:
            msg = "Same timing. Try the other warning."
        else:
            change = (a["travel_ticks"] - b["travel_ticks"]) * (
                1 if b["timing"] == "Early" else -1
            )
            msg = (
                f"Early warning saved {change:.2f} ticks."
                if change > 0
                else f"Early warning cost {-change:.2f} ticks."
                if change < 0
                else "Both trips took the same time."
            )
    elif current["route"] == "surface":
        msg = "The warning arrived in time to divert."
    elif current["route"] == "freeway":
        msg = "Past the exit. Staying on the freeway."
    else:
        msg = f"Route choice happens at tick {FORK_TICK}."
    app.label(45, 433, msg, 15, BLUE, "bold")
    app.label(45, 458, "Trip time includes waiting to enter the road.", 12, MUTED)
