"""Read-only route grouping for the two shore diagrams.

The shields describe modeled corridor boundaries, never a vehicle's trip
origin or a surveyed lane assignment. See ../../docs/oakland-connections.md.
"""

from comparison_window import GOLD
from replay_demo import MINT, NAVY, PAPER
from shore_graph import ESSEX, FREMONT, label

BLUE = "#a9dfff"
ROAD = "#294756"
SHIELD = "#154980"
BAND = "#b2343e"


def endpoint(key):
    """Interpret one authored link at its nearest modeled boundary."""
    if key == ESSEX:
        return "Essex St"
    if key == FREMONT:
        return "Fremont / Folsom"
    east = key.startswith("east.")
    route = "I-80 east" if east else "I-80 west"
    if ".deck." in key:
        return f"{route} · Bay Bridge"
    if ".oakland.ramp." in key:
        return "I-580 east · Hayward" if east else "I-580 west · Oakland"
    if ".oakland." in key:
        return f"{route} · Eastshore"
    if ".sf." in key:
        return "I-80 east · San Francisco" if east else "I-80 west · toward US-101"
    raise ValueError("Unknown shore endpoint")


def branch(row):
    return ".ramp." in row["source"] or ".ramp." in row["target"]


def lane_name(row):
    return label(row["source"] if ".deck." in row["source"] else row["target"])


def description(row):
    return f"{row['label']}    {endpoint(row['source'])}  →  {endpoint(row['target'])}"


def detail(row):
    lane = lane_name(row)
    if not branch(row):
        return f"{lane} continues straight across the deck edge."
    entering = ".ramp." in row["source"]
    verb = "merges into" if entering else "diverges from"
    return f"{row['label']} {verb} {lane}. {lane} continues straight."


def guide(app, points, color=BLUE, width=1):
    app.view.create_line(
        *(app.px(v) for p in points for v in p), width=max(1, app.px(width)), fill=color
    )


def shield(app, x, y, number):
    """Original compact route symbol drawn with the report palette."""
    outline = (
        (-22, -18),
        (0, -15),
        (22, -18),
        (25, -8),
        (24, 4),
        (18, 13),
        (0, 21),
        (-18, 13),
        (-24, 4),
        (-25, -8),
    )
    app.view.create_polygon(
        *(app.px(v) for a, b in outline for v in (x + a, y + b)),
        fill=SHIELD,
        outline=PAPER,
        width=max(1, app.px(1)),
    )
    guide(app, [(x - 21, y - 13), (x, y - 10), (x + 21, y - 13)], BAND, 5)
    app.text(x, y + 3, str(number), 16, PAPER, True, "center")


def through_labels(app, project, oakland):
    """Use brackets and short guides to span the five labeled lanes per group."""
    for east, base in ((True, 72), (False, 240)):
        _, mid = project((380, base + 48))
        offset = 16 if oakland else 3
        center = mid - offset if east else mid + offset
        guide(
            app,
            [
                (147, center - 46),
                (139, center - 46),
                (139, center + 46),
                (147, center + 46),
            ],
        )
        app.text(82, center - 34, "FROM" if east else "TO", 13, MINT, True, "center")
        shield(app, 82, center, 80)
        left = "Bay Bridge" if oakland else ("San Francisco" if east else "US-101")
        app.text(82, center + 36, left, 13, PAPER, True, "center")
        for lane in range(1, 6):
            _, y = project((380, base + (lane - 1) * 24))
            at = center + (lane - 3) * 23
            guide(app, [(201, at), (218, y)])
            app.text(
                174, at, f"L_{'E' if east else 'W'}{lane}", 13, PAPER, True, "center"
            )
        half = abs(project((380, base))[1] - mid)
        guide(
            app,
            [
                (759, mid - half),
                (769, mid - half),
                (769, mid + half),
                (759, mid + half),
            ],
        )
        route_group(
            app,
            mid,
            80,
            "TO" if east else "FROM",
            ("Berkeley" if east else "Eastshore") if oakland else "Bay Bridge",
        )


def route_group(app, mid, number, verb, name):
    shield(app, 805, mid, number)
    app.text(837, mid - 10, verb, 12, MINT, True)
    app.text(837, mid + 10, name, 13, PAPER, True)


def ramp_labels(app, project, oakland):
    if not oakland:
        for y, text in ((0, "From Essex St"), (408, "To Fremont / Folsom")):
            _, at = project((0, y))
            app.text(196, at, text, 14, PAPER, True, "e")
        return
    for direction, offset in (("east", 0), ("west", 408)):
        _, mid = project((1500, offset))
        for n in range(1, 4):
            x, y = project((1500, offset + (n - 2) * 24))
            at = mid + (n - 2) * 22
            guide(app, [(x + 6, y), (753, at)])
            app.text(763, at, str(n), 13, PAPER, True, "center")
        if direction == "east":
            route_group(app, mid, 580, "TO", "Hayward")
        else:
            route_group(app, mid, 580, "FROM", "Oakland")


def draw_map(app, selected, project, *, oakland):
    """Highlight just the selected branch while keeping through paths intact."""
    ramps = [c for c in app.study.connections if branch(c)]
    direct = [c for c in app.study.connections if not branch(c)]
    for row in ramps:
        path = row["points"][1:] if ".deck." in row["source"] else row["points"][:-1]
        app.line(path, ROAD, 9)
        active = row["index"] == selected["index"]
        app.line(
            path, GOLD if active else BLUE, 5 if active else 2, arrow=True, dashed=True
        )
    for row in direct:
        app.line(row["points"], ROAD, 9)
        app.line(row["points"], MINT, 2, arrow=True)
        if row["index"] == selected["index"]:
            app.line(row["points"], GOLD, 4, arrow=True)
    through_labels(app, project, oakland)
    ramp_labels(app, project, oakland)
    seam = 1280 if oakland else 380
    x, mid = project((seam, 204))
    # Only authored ramp endpoints get nodes. Crossings elsewhere never join.
    for ramp in ramps:
        join = ramp["points"][-2] if ".ramp." in ramp["source"] else ramp["points"][1]
        cx, cy = project(join)
        active = ramp["index"] == selected["index"]
        app.view.create_oval(
            app.px(cx - 5),
            app.px(cy - 5),
            app.px(cx + 5),
            app.px(cy + 5),
            fill=GOLD if active else BLUE,
            outline=NAVY,
            width=max(1, app.px(2)),
        )
    app.text(
        900,
        253,
        "Dashed ramps join only at the dots.",
        13,
        PAPER,
        False,
        "e",
    )
    app.text(x, mid, "↑  Deck edge  ↓", 13, PAPER, True, "center")
    for row in app.study.sample(app.p.step)["vehicles"]:
        color = GOLD if row["direction"] == "east" else BLUE
        app.line([row["rear"], row["front"]], NAVY, 12)
        app.line([row["rear"], row["front"]], color, 8)
        cx, cy = project(row["front"])
        app.view.create_oval(
            app.px(cx - 5),
            app.px(cy - 5),
            app.px(cx + 5),
            app.px(cy + 5),
            fill=color,
            outline=NAVY,
            width=max(1, app.px(2)),
        )
