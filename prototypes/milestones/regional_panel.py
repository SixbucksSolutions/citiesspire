"""Two-way trip inspection and comparisons for the native road editor."""

from first_network import NAMES, REVERSE, SOUTH
from replay_demo import INK, LINE, MINT, MUTED, NAVY, PAPER, RUST, TEAL

DIRECTIONS = (("north", "To bridge"), ("south", "From bridge"))
KINDS = (("car", "Cars"), ("truck", "Trucks"))
BLUE = "#245897"


def trip_status(run, trip):
    body = run.tracked_body
    if trip["route"] not in run.plan.routes:
        return "No legal route"
    if run.finished_at.get(trip["slot"], len(run.frames)) <= run.step:
        return "Trip finished"
    if body is None:
        return (
            "Waiting to enter"
            if run.tick >= trip["arrival"]
            else f"Due at tick {trip['arrival']}"
        )
    if body["reserved"]:
        return "Crossing the junction"
    if body["speed"] == 0:
        return "Stopped"
    approach, box, _ = run.plan.routes[trip["route"]]
    return (
        "Leaving the city"
        if body["rear"] > approach.length + box.length
        else "Approaching junction"
    )


def follow_panel(app):
    run = app.run
    trip = run.trips[run.tracked] if run.tracked is not None else None
    app.rect(20, 88, 268, 206, NAVY)
    app.text(34, 111, "Follow a trip", 18, PAPER, True)
    app.text(274, 112, "Click to cycle", 13, MINT, False, "e")
    for i, (direction, label) in enumerate(DIRECTIONS):
        y = 134 + 43 * i
        app.text(34, y + 17, label, 14, MINT if i == 0 else "#9ecbff", True)
        for k, (kind, _) in enumerate(KINDS):
            active = trip is not None and (trip["direction"], trip["kind"]) == (
                direction,
                kind,
            )
            app.button(
                126 + 77 * k,
                y,
                71,
                kind.title(),
                lambda d=direction, t=kind: app.follow(d, t),
                active,
            )
    if trip:
        route = (
            f"#{trip['slot']}   {NAMES[trip['origin']]} → {NAMES[trip['destination']]}"
        )
        app.text(34, 240, route, 16, "#ffeb59", True)
        app.text(34, 269, trip_status(run, trip), 14, PAPER)
    else:
        app.text(34, 240, "Select a car or truck.", 16, PAPER, True)
        app.text(34, 269, "A yellow ring follows its trip.", 14, MINT)


def access_panel(app):
    run = app.run
    plan = run.plan
    app.text(984, 250, "Bridge access", 17, INK, True)
    for col, (_, direction) in enumerate(DIRECTIONS):
        app.text(
            1146 + 102 * col,
            251,
            direction,
            14,
            TEAL if not col else BLUE,
            True,
            "center",
        )
    for row, origin in enumerate(SOUTH):
        y = 273 + 45 * row
        app.text(984, y + 17, NAMES[origin], 16, INK, True)
        for col, key in enumerate((origin, REVERSE[row])):
            x = 1098 + 102 * col
            available = plan.connected(key)
            allowed = key in plan.routes
            color = TEAL if not col else BLUE
            app.rect(
                x,
                y,
                96,
                36,
                ("#def3eb" if not col else "#e4effa")
                if allowed
                else "#f7e7db"
                if available
                else "#e9ece7",
                LINE,
            )
            app.text(
                x + 48,
                y + 17,
                "Open" if allowed else "Closed" if available else "No link",
                15,
                color if allowed else RUST if available else MUTED,
                True,
                "center",
            )
            if available and not run.running:
                app.buttons.append(
                    (x, y, 96, 36, lambda k=key: app.edit(plan.toggle(k), "rule"))
                )
    app.text(
        984,
        376,
        "Pause to edit. Each change resets both flows."
        if run.running
        else "Click a direction to close or reopen it.",
        14,
        MUTED,
    )
    for i, (name, blocked) in enumerate(
        (("Test full exit", True), ("Always open", False))
    ):
        app.button(
            984 + 160 * i,
            396,
            152,
            name,
            (lambda b=blocked: app.edit(plan, "exit", b)) if not run.running else None,
            run.blocked == blocked,
        )


def comparison_panel(app):
    run = app.run
    frame = run.frame
    app.text(984, 464, "Regional trips", 19, INK, True)
    app.text(
        1296,
        465,
        f"{frame['completed']} / {frame['requested']} finished",
        15,
        TEAL,
        True,
        "e",
    )
    columns = (
        (1080, "Done", "completed"),
        (1132, "Left", "unfinished"),
        (1199, "No route", "unserved"),
        (1243, "Peak", "peak"),
        (1296, "Wait", "waiting"),
    )
    app.text(984, 497, "Type", 14, MUTED)
    for x, label, _ in columns:
        app.text(x, 497, label, 14, MUTED, False, "e")
    for i, (direction, title) in enumerate(DIRECTIONS):
        top = 523 + 126 * i
        app.rect(984, top - 11, 312, 23, "#e6f2ec" if not i else "#e4effa")
        app.text(992, top, title, 14, TEAL if not i else BLUE, True)
        for k, (kind, label) in enumerate(KINDS):
            key = f"{direction}_{kind}"
            y = top + 29 + k * 50
            for row, stats in enumerate((frame, run.before)):
                app.text(
                    984,
                    y + row * 20,
                    "Before" if row else label,
                    13 if row else 15,
                    MUTED if row else INK,
                    not row,
                )
                for x, _, field in columns:
                    value = stats["groups"][key][field] if stats else None
                    formatted = (
                        "—"
                        if value is None
                        else f"{value:.1f}"
                        if field == "waiting"
                        else str(value)
                    )
                    color = (
                        MUTED if row else RUST if field == "unserved" and value else INK
                    )
                    app.text(
                        x,
                        y + row * 20,
                        formatted,
                        13 if row else 15,
                        color,
                        not row,
                        "e",
                    )
    app.rect(984, 760, 312, 1, LINE)
    app.text(984, 782, "Left includes trips due later. Peak is max queue.", 13, MUTED)
    app.text(984, 806, "Wait in vehicle-ticks. Before uses the same tick.", 13, MUTED)
