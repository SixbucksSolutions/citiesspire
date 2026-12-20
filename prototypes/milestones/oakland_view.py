"""Oakland station diagram with explicit lane counts and illustrative pairings."""

from itertools import pairwise

from comparison_window import GOLD
from replay_demo import MINT, NAVY, PAPER
from shore_view import BLUE, ROAD, guide, shield

FAN = "#203542"
STATIONS = (
    (380, 221),
    (1280, 330),
    (1500, 430),
    (1600, 460),
    (1750, 540),
    (1820, 575),
    (2050, 700),
    (2150, 733),
)


def interpolate(x, values):
    for (left, a), (right, b) in pairwise(values):
        if x <= right:
            return a + (b - a) * (x - left) / (right - left)
    return values[-1][1]


def _station_project(point):
    """Spread each station independently while preserving ordered lane bundles."""
    x, y = point
    px = interpolate(x, STATIONS)
    if y < 228:
        scale = interpolate(x, ((380, 0.58), (1280, 0.58), (1500, 0.4), (2150, 0.4)))
        top = interpolate(x, ((380, 314), (1280, 314), (1500, 344), (2150, 344)))
    else:
        stations = (
            (380, 240, 336, 486, 553.2),
            (1280, 240, 336, 486, 553.2),
            (1500, 336, 696, 478, 590),
            (1600, 336, 696, 478, 590),
            (1750, 288, 744, 478, 598),
            (1820, 288, 744, 478, 598),
            (1990, 384, 648, 490, 574.48),
            (2150, 384, 648, 490, 574.48),
        )
        for left, right in pairwise(stations):
            if x <= right[0]:
                t = (x - left[0]) / (right[0] - left[0])
                blend = t * t * (3 - 2 * t)
                low, high, top, bottom = (
                    a + (b - a) * blend
                    for a, b in zip(left[1:], right[1:], strict=True)
                )
                return px, top + (y - low) * (bottom - top) / (high - low)
        return px, 490 + (y - 384) * 0.32
    return px, top + y * scale


def project(point):
    """Move whole direction bundles without reversing lane order or stationing."""
    x, y = _station_project(point)
    return x, y + (170 if point[1] < 228 else -170)


def bracket(app, x, top, bottom, *, left=False):
    tip = x + 9 if left else x - 9
    guide(app, [(tip, top), (x, top), (x, bottom), (tip, bottom)], PAPER, 2)


def labels(app):
    for east, base, center in ((True, 72, 555), (False, 240, 363)):
        name = "E" if east else "W"
        bracket(app, 139, center - 49, center + 49, left=True)
        app.text(80, center - 35, "FROM" if east else "TO", 13, MINT, True, "center")
        shield(app, 80, center, 80)
        app.text(80, center + 37, "Bay Bridge", 13, PAPER, True, "center")
        for lane in range(1, 6):
            _, road_y = project((380, base + (lane - 1) * 24))
            label_y = center + (lane - 3) * 23
            guide(app, [(198, label_y), (217, road_y)], PAPER)
            app.text(173, label_y, f"L_{name}{lane}", 13, PAPER, True, "center")
    for base, count, number, verb, destination in (
        (0, 3, 80, "TO", "Berkeley"),
        (96, 3, 580, "TO", "Hayward"),
        (192, 2, 880, "TO", "I-880"),
        (384, 3, 80, "FROM", "Eastshore"),
        (600, 3, 580, "FROM", "Oakland"),
    ):
        _, top = project((2150, base))
        _, bottom = project((2150, base + (count - 1) * 24))
        label_centers = {0: 516, 96: 562, 192: 608}
        mid = label_centers[base] if base in label_centers else (top + bottom) / 2
        bracket(app, 754, top - 3, bottom + 3)
        guide(app, [(754, (top + bottom) / 2), (766, mid)], PAPER, 2)
        shield(app, 792, mid, number)
        app.text(824, mid - 10, verb, 12, MINT, True)
        app.text(824, mid + 10, destination, 13, PAPER, True)
    for x, label in ((280, "5 DECK"), (445, "8 LANES"), (555, "6 + 2 I-880")):
        app.text(x, 496, label, 12, PAPER, True, "center")
    for x, label in ((280, "5 DECK"), (445, "16 METER"), (555, "20 TOLL")):
        app.text(x, 294, label, 12, PAPER, True, "center")
    guide(app, [(575, 321), (606, 294)], PAPER)
    app.text(611, 294, "I-880 / W Grand", 12, PAPER, True)
    guide(app, [(575, 428), (589, 437)], PAPER)
    app.text(595, 437, "I-880 · HOV", 12, PAPER, True)


def draw_map(app, selected):
    app.box(330, 504, 245, 103, FAN)
    app.box(330, 305, 245, 128, FAN)
    for row in app.study.routes:
        app.line(row["points"], ROAD, 3)
    for row in app.study.routes:
        color = (
            PAPER
            if row["road"].startswith("I-880")
            else (MINT if row["road"] == "I-80" else BLUE)
        )
        app.line(row["points"], color, 1, arrow=True, dashed=True)
    for row in app.study.routes:
        if row["bypass_path"]:
            start = next(i for i, (x, _) in enumerate(row["points"]) if x <= 2050)
            app.line(row["points"][start:-1], "#daa6ff", 3, dashed=True)
    for index in selected["routes"]:
        app.line(app.study.routes[index]["points"], GOLD, 2, arrow=True, dashed=True)
    labels(app)
    app.text(
        900,
        466,
        "Dashed paths are estimates. Crossings do not connect.",
        13,
        PAPER,
        False,
        "e",
    )
    app.text(280, 609, "EAST →", 12, PAPER, True, "center")
    app.text(280, 442, "← WEST", 12, PAPER, True, "center")
    for row in app.study.sample(app.p.step)["vehicles"]:
        color = GOLD if row["direction"] == "east" else BLUE
        width = 5 if row["kind"] == "truck" else 3
        app.line([row["rear"], row["front"]], NAVY, width + 2)
        app.line([row["rear"], row["front"]], color, width)
        cx, cy = project(row["front"])
        app.view.create_oval(
            app.px(cx - 3),
            app.px(cy - 3),
            app.px(cx + 3),
            app.px(cy + 3),
            fill=color,
            outline=PAPER if row["yielding"] else NAVY,
            width=max(1, app.px(1)),
        )


def description(row, routes):
    roads = {routes[i]["road"] for i in row["routes"]}
    names = [
        road for road in ("I-80", "I-580", "I-880", "I-880 / W Grand") if road in roads
    ]
    corridors = " / ".join(names)
    movement = (
        f"FROM Bay Bridge → {corridors}"
        if row["direction"] == "east"
        else f"FROM {corridors} → Bay Bridge"
    )
    return f"{row['label']}    {movement}"


def detail(row):
    if row["ramp"] is None:
        return "Highlighted possibilities through the selected deck lane. All lane pairings are estimates."
    if row["direction"] == "east":
        return "Right three leave for I-580 east. Lane pairings are estimates."
    return "I-580 enters on the driver's left before the plaza. Lane pairings are estimates."
