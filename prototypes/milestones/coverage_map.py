"""Read-only station diagram for the bounded crossing. See docs/corridor-coverage.md."""

from itertools import pairwise

from comparison_window import GOLD
from coverage_network import name
from lane_diagram import ramp_offset
from replay_demo import CYAN, NAVY, PAPER
from shore_graph import ESSEX, FREMONT, LOWER
from shore_view import guide

DIM = "#668694"
LINK = "#a7d3de"
BASE = "#183947"
STATIONS = (
    (0, 184),
    (380, 294),
    (760, 420),
    (900, 530),
    (1280, 648),
    (1600, 739),
    (1820, 782),
    (2150, 829),
)


def station(x):
    for (a, u), (b, v) in pairwise(STATIONS):
        if x <= b:
            return u + (x - a) * (v - u) / (b - a)
    return STATIONS[-1][1] + (x - 2150) * 0.14


def project(direction, point):
    """At each shoreline, the same station transform applies to every section."""
    x, y = point
    # Interpolate the two outer lane centers first. This keeps each fan
    # monotone and gives the island and SF ramps separate boundary points.
    t = ramp_offset(x, 1280, 220, 1)
    if direction == "west":
        top = 240 + 96 * t
        position = 287 - 32 * t + (y - top) * (59.52 + 62.88 * t) / (96 + 264 * t)
        if x < 380 and y > 336:
            position = 346.52 + (y - 336) * 0.4
    else:
        top = 72 - 72 * t
        position = 435 - 21 * t + (y - top) * (59.52 + 22.8 * t) / (96 + 72 * t)
        if x < 380 and y < 72:
            position = 435 + (y - 72) * 0.38
    return station(x), position


def dot(app, point, radius, color):
    x, y = point
    app.view.create_oval(
        app.px(x - radius),
        app.px(y - radius),
        app.px(x + radius),
        app.px(y + radius),
        outline=NAVY,
        width=max(1, app.px(1.5)),
        fill=color,
    )


def label(key):
    if key == FREMONT:
        return "Fremont St"
    if ".ybi." in key:
        return "YBI " + key[0].upper() + " " + key.split(".")[-1]
    if ".deck." in key:
        return name(key) + " · " + key[-1]
    return name(key)


def draw_map(app, study, step):
    selected = set(study.path)
    corridor = study.corridor
    text = app.text
    app.box(24, 194, 920, 366, NAVY)
    app.box(403, 232, 146, 303, BASE)
    for x, caption in (
        (110, "SAN FRANCISCO"),
        (476, "YERBA BUENA ISLAND"),
        (848, "OAKLAND"),
    ):
        text(x, 216, caption, 14, PAPER, True, "center")
    text(163, 259, "←   WESTBOUND", 14, LINK, True)
    text(283, 414, "EASTBOUND   →", 14, LINK, True)
    text(475, 393, "Local ramps only", 13, PAPER, True, "center")

    # Short island arms end locally. A dot marks an actual ramp attachment.
    def segment(key, highlight):
        s = corridor.links[key]
        points = [project(s.direction, p) for p in s.points]
        ramp = key in (ESSEX, FREMONT) or ".ybi." in key
        color = GOLD if highlight else LINK if ramp else DIM
        if highlight or ramp:
            guide(app, points, NAVY, 8 if highlight else 6)
        guide(app, points, color, 4 if highlight else 2)

    for key in corridor.links:
        if key != LOWER and key not in selected:
            segment(key, False)
    for key in study.path:
        segment(key, True)
    for key in (
        ESSEX,
        FREMONT,
        "east.ybi.entry",
        "east.ybi.exit",
        "west.ybi.entry",
        "west.ybi.exit",
    ):
        s = corridor.links[key]
        enters = key == ESSEX or key.endswith(".entry")
        dot(
            app,
            project(s.direction, s.points[-1 if enters else 0]),
            4,
            GOLD if key in selected else LINK,
        )
    for direction, center in (("west", 287), ("east", 435)):
        for n in range(1, 6):
            lane = f"{direction}.deck.D{n}.part.1"
            row = center + (n - 1) * 24 * 0.62
            label_y = center + 29.76 + (n - 3) * 21
            guide(app, [(159, label_y), (179, row)], LINK)
            text(
                154,
                label_y,
                name(lane),
                12,
                GOLD if lane in selected else PAPER,
                True,
                "e",
            )
    for x, y, caption in (
        (44, 317, "To I-80"),
        (44, 465, "From I-80"),
        (44, 380, "Fremont / Folsom"),
        (44, 401, "From Essex St"),
        (755, 295, "From plaza"),
        (755, 318, "Meters 1–16"),
        (842, 424, "I-80"),
        (842, 473, "I-580"),
        (842, 514, "I-880"),
    ):
        text(x, y, caption, 13, PAPER, True)
    for x, y, caption in (
        (420, 243, "On"),
        (530, 243, "Off"),
        (420, 540, "Off"),
        (530, 540, "On"),
    ):
        text(x, y, caption, 12, PAPER, True, "center")
    # The cyan body uses the same projection as the selected route.
    if step < study.focus.end:
        row = study.focus.rows[step]
        direction = study.focus.sections[0].direction
        rear, front = (project(direction, row[k]) for k in ("rear", "front"))
        guide(app, [rear, front], NAVY, 12)
        guide(app, [rear, front], CYAN, 8)
        dot(app, front, 5, CYAN)
    text(43, 539, "Gold path   ·   Cyan car", 14, PAPER, True)
    text(921, 539, "Estimated lane links", 14, LINK, False, "e")


def destinations(app, study):
    """Compare each sink against the path inventory for the selected origin."""
    app.box(24, 194, 920, 366, NAVY)
    source = study.path[0]
    text = app.text
    text(45, 223, "Destinations from " + name(source), 20, PAPER, True)
    text(921, 223, "Test copy" if study.fault else "Actual graph", 16, GOLD, True, "e")
    expected = {p[-1] for p in study.corridor.paths if p[0] == source}
    absent = {b for a, b in study.audit["unreachable"] if a == source}
    extra = {p[-1] for p in study.audit["unexpected_paths"] if p[0] == source}
    for col, direction in enumerate(("east", "west")):
        x = 45 + col * 456
        text(x, 260, direction.upper() + "BOUND", 14, LINK, True)
        targets = [k for k in study.corridor.sinks if k.startswith(direction + ".")]
        for i, key in enumerate(targets):
            y = 289 + i * 26
            if key in absent or key in extra:
                status, tint = ("Missing" if key in absent else "Unexpected"), "#ffb099"
            elif key in expected:
                status, tint = "Connected", CYAN
            else:
                status, tint = "No path", LINK
            text(x, y, name(key), 15, PAPER, key == study.path[-1])
            text(x + 392, y, status, 14, tint, True, "e")
    text(
        45,
        534,
        "No path means the inventory has no turn sequence from this lane. These probes never change lanes.",
        15,
        PAPER,
    )
