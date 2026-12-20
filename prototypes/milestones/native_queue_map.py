"""Original corridor schematic for the accepted native queue playback.

Only presentation geometry lives here; positions follow the accepted centerlines.
"""

from corridor import LENGTHS, PATHS, on_road
from motion import PROFILES

INK = "#102e3b"
PAPER = "#fffdf5"
LAND = "#e2e9dd"
WATER = "#c5e1e8"
ROAD = "#314e5c"
FOCUS = "#ffe06a"


def project(point):
    """Keep one uniform scale for every accepted road and body position."""
    x, y = point
    return 150 + (x - 429) * 0.86, 218 + (y - 76) * 0.86


def draw_map(app, frame, vehicles, focus):
    """Draw a committed substep without changing simulation or playback state."""
    px = app.px
    view = app.view

    def line(points, color, width, *, dashed=False):
        coords = [px(value) for point in points for value in point]
        options = {"fill": color, "width": max(1, px(width))}
        if dashed:
            options["dash"] = (max(1, px(6)), max(1, px(5)))
        view.create_line(*coords, **options)

    def road(name, color, width, *, dashed=False):
        line([project(p) for p in PATHS[name]], color, width, dashed=dashed)

    def label(x, y, width, title, *, dark=True):
        app.box(x, y - 14, width, 28, INK if dark else PAPER)
        app.text(x + 9, y, title, 13, PAPER if dark else INK, True)

    def gate(distance, color):
        x, y = project(on_road("bridge", distance, None))
        a, b = project(on_road("bridge", distance - 3, None))
        c, d = project(on_road("bridge", distance + 3, None))
        length = max(1, ((c - a) ** 2 + (d - b) ** 2) ** 0.5)
        dx, dy = -(d - b) / length * 12, (c - a) / length * 12
        line([(x - dx, y - dy), (x + dx, y + dy)], INK, 7)
        line([(x - dx, y - dy), (x + dx, y + dy)], color, 3)
        return x, y

    app.box(0, 132, 778, 742, WATER)
    view.create_polygon(
        *[
            px(n)
            for n in (
                0,
                132,
                368,
                132,
                389,
                240,
                360,
                310,
                398,
                369,
                434,
                458,
                478,
                570,
                495,
                690,
                502,
                874,
                0,
                874,
            )
        ],
        fill=LAND,
        outline="",
    )
    line(
        [
            (368, 182),
            (389, 240),
            (360, 310),
            (398, 369),
            (434, 458),
            (478, 570),
            (495, 690),
            (502, 824),
        ],
        "#739ba3",
        2,
    )
    app.box(0, 132, 778, 57, INK)
    app.text(24, 155, "FOLLOW THE CORRIDOR", 17, PAPER, True)
    app.text(24, 177, "Accepted centerlines · schematic distances", 12, "#d0e2e7")
    app.text(751, 158, f"CAR #{focus}", 18, FOCUS, True, "e")
    app.text(695, 430, "SAN", 19, INK, True, "center")
    app.text(695, 455, "FRANCISCO", 15, INK, True, "center")
    app.text(695, 480, "BAY", 19, INK, True, "center")
    app.text(41, 230, "N ↑", 17, INK, True)
    app.text(31, 589, "SAN FRANCISCO", 13, INK, True)

    for name in PATHS:
        if name == "freeway" and not frame["freeway"]:
            road(name, PAPER, 9)
            road(name, "#4d6470", 3, dashed=True)
        else:
            road(name, PAPER, 20)
            road(name, ROAD, 15)
            road(name, "#bed2d6", 1, dashed=True)
    label(65, 750, 78, "I-280")
    label(405, 764, 88, "US-101")
    label(105, 472, 113, "I-280 merge")
    label(103, 400, 112, "Surface link")
    label(391, 457, 175, "Freeway" if frame["freeway"] else "Future freeway · dashed")
    label(463, 263, 113, "Bay Bridge")
    stop_x, stop_y = gate(0, FOCUS)
    label(413, 359, 187, "Bridge entry · merge")
    line([(413, 359), (stop_x + 13, stop_y + 6)], INK, 1)
    exit_x, exit_y = gate(LENGTHS["bridge"], PAPER)
    label(624, 218, 131, "EXIT GATE →")

    target = None
    for body in sorted(frame["vehicles"], key=lambda row: row["slot"] == focus):
        request = vehicles[body["slot"]]
        length = PROFILES[request["kind"]].length
        front = project(on_road(body["road"], body["front"], body["entering_from"]))
        rear = project(
            on_road(body["road"], body["front"] - length, body["entering_from"])
        )
        selected = body["slot"] == focus
        if selected:
            target = (body, front)
            line([rear, front], INK, 10)
        line([rear, front], FOCUS if selected else "#c3d5dd", 6 if selected else 4)

    # The callout sits in open water, away from the lower approach roads.
    if target:
        body, point = target
        # Mark the car without drawing a leader line through the road labels.
        view.create_oval(
            px(point[0] - 12),
            px(point[1] - 12),
            px(point[0] + 12),
            px(point[1] + 12),
            outline=INK,
            width=max(1, px(4)),
        )
        view.create_oval(
            px(point[0] - 12),
            px(point[1] - 12),
            px(point[0] + 12),
            px(point[1] + 12),
            outline=FOCUS,
            width=max(1, px(2)),
        )
        status = "STOPPED" if body["speed"] == 0 else "MOVING"
        detail = f"{body['road'].upper()} · speed {body['speed']} px/substep"
    elif focus in frame.get("departed", []):
        status, detail = "CROSSED EXIT GATE", "This substep · trip completed"
        view.create_oval(
            px(exit_x - 11),
            px(exit_y - 11),
            px(exit_x + 11),
            px(exit_y + 11),
            fill=FOCUS,
            outline=INK,
            width=px(3),
        )
    else:
        status = frame.get("focus_status", "NOT VISIBLE ON MAP")
        detail = "Awaiting admission or already departed"
        if status == "crossed exit gate":
            detail = "Trip completed · downstream of exit gate"
        elif status == "off map":
            detail = "Waiting to enter at the origin gateway"
        elif status == "not arrived":
            detail = "Demand has not reached this request yet"
    app.box(442, 690, 312, 108, INK)
    app.box(442, 690, 5, 108, FOCUS)
    app.text(460, 713, f"CAR #{focus} · {status.upper()}", 14, FOCUS, True)
    app.text(460, 741, detail, 12, PAPER)
    origin = vehicles.get(focus, {}).get("origin", "unknown")
    app.text(460, 775, f"Origin {origin.upper()}  →  bridge exit", 12, PAPER)

    app.box(0, 819, 778, 55, INK)
    app.text(23, 841, "━ Focus car", 13, FOCUS, True)
    app.text(164, 841, "━ Other traffic", 13, "#d0e2e7")
    app.text(
        755,
        841,
        f"{frame['queued']} queued · {frame['offmap']} off map · "
        f"{frame['completed']} exited",
        13,
        PAPER,
        anchor="e",
    )
    app.box(23, 862, 732, 4, "#46616d")
    app.box(23, 862, 732 * app.p.step / app.p.end, 4, FOCUS)
