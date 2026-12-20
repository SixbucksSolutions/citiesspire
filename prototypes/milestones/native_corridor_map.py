"""Schematic station projection for the bounded corridor. No route decisions."""

from comparison_window import GOLD
from replay_demo import CYAN, NAVY, PAPER

ROAD = "#2f4b59"
DIVIDER = "#517383"
TRUCK = "#adbfff"
CAR = "#c1deee"
STOPPED = "#ffac91"
ZONE = "#396c70"
TEXT = "#bed7e2"
LEFT, SF, OAK, RIGHT = 163, 356, 962, 1154
WEST, EAST, PITCH = 269, 415, 20
SF_STATION = 380
SCALE = (OAK - SF) / 900
ISLAND_W = SF + 380 * SCALE
ISLAND_E = SF + 520 * SCALE


def smooth(t):
    q = max(0.0, min(1.0, t))
    return q * q * (3 - 2 * q)


def project(station):
    if station < SF_STATION:
        return LEFT + station * (SF - LEFT) / SF_STATION
    if station <= 1280:
        return SF + (station - SF_STATION) * SCALE
    return OAK + (station - 1280) * (RIGHT - OAK) / 220


def track(x, side, lane):
    """Keep westbound above eastbound and preserve lane order in both bands."""
    base = (WEST if side == "west" else EAST) + (lane - 1) * PITCH
    if side == "west":
        if x < SF:
            return base + (-22 if lane < 3 else 10 if lane > 3 else -9) * smooth(
                (SF - x) / 120
            )
        return base + (lane - 3) * 6 * smooth((x - OAK) / 150)
    if x > OAK:
        return base + (-13 if lane < 3 else 15 if lane > 3 else 0) * smooth(
            (x - OAK) / 106
        )
    return base


def essex(x):
    return (
        539
        - 60 * smooth((x - LEFT) / (project(130) - LEFT))
        - 24 * smooth((x - project(130)) / (project(202) - project(130)))
    )


def ramp(x, side, entry):
    west = side == "west"
    deck = WEST if west else EAST + 4 * PITCH
    start = ISLAND_E if west != entry else ISLAND_W
    delta = (x - start) * (1 if west == entry else -1)
    return deck + (-34 if west else 36) * smooth(delta / 29)


def local_station(layout, route, distance):
    """Project the #0070 polyline distances onto shared deck stations."""
    path = layout["paths"][route]
    for i, key in enumerate(path):
        size = layout["links"][key]["length_e7"] / 1e7
        if distance < size or i == len(path) - 1:
            if key == "east.ybi.exit":
                return 760 + distance / size * 51, "exit"
            if key == "east.ybi.entry":
                return 849 + distance / size * 51, "entry"
            section = (
                0
                if ".approach." in key
                else int(key[-1])
                if ".deck." in key
                else 4
                if ".gain." in key
                else 5
                if ".split." in key
                else 6
            )
            edges = (0, 380, 760, 900, 1280, 1355, 1430, 1500)
            return edges[section] + distance / size * (
                edges[section + 1] - edges[section]
            ), None
        distance -= size
    raise ValueError("Missing schematic path")


def point(v, layout, trip, distance):
    if v["direction"] == "west":
        x = project(1500 - distance)
        return x, track(x, "west", 1 + v["y"] / 24)
    if v["slot"] >= 20:
        station, branch = local_station(layout, trip["initial_path"], distance)
        x = project(station)
        if branch:
            return x, ramp(x, "east", branch == "entry")
        return x, track(x, "east", {20: 1, 21: 4, 22: 5, 23: 5}[v["slot"]])
    x = project(distance)
    if v["lane"] == 3:
        return x, essex(x)
    return x, track(x, "east", v["lane"] + 1)


def draw(app, sample, *, east_release=980):
    """Draw active paths only. Independent receivers separate at both shores."""
    frame = app.study
    layout = frame.configs[frame.mode]["layout"]

    def line(points, color, width):
        app.view.create_line(
            *(app.px(v) for xy in points for v in xy),
            fill=color,
            width=max(1, app.px(width)),
        )

    def curve(a, b, fn, color, width):
        coords = [a + (b - a) * i / 48 for i in range(49)]
        line([(x, fn(x)) for x in coords], color, width)

    app.box(24, 193, 1272, 385, NAVY)
    for x, label in (
        (44, "SAN FRANCISCO"),
        (660, "YERBA BUENA ISLAND"),
        (1274, "OAKLAND"),
    ):
        app.text(
            x,
            214,
            label,
            14,
            TEXT,
            True,
            "w" if x == 44 else "e" if x == 1274 else "center",
        )
    for x in (SF, ISLAND_W, ISLAND_E, OAK):
        app.box(x - 1, 249, 2, 271, DIVIDER)
    # A shaded strip connects the two lanes of the mandatory weave.
    start = project(1500 - frame.configs[frame.mode]["inputs"]["change_at"])
    app.box(SF, WEST + 2 * PITCH - 8, start - SF, PITCH + 16, ZONE)
    for side in ("west", "east"):
        for lane in range(1, 6):
            curve(LEFT, RIGHT, lambda x, s=side, n=lane: track(x, s, n), ROAD, 14)
    for entry in (False, True):
        for side in ("east", "west"):
            west = side == "west"
            seam = ISLAND_E if west != entry else ISLAND_W
            tip = seam + (51 * SCALE if west == entry else -51 * SCALE)
            curve(seam, tip, lambda x, s=side, b=entry: ramp(x, s, b), ROAD, 11)
            app.text(
                seam + (-6 if tip > seam else 6),
                ramp(tip, side, entry),
                "IN" if entry else "OUT",
                11,
                TEXT,
                True,
                "e" if tip > seam else "w",
            )
    # Essex is a schematic flyover. The dark casing keeps the crossed
    # through lanes visually separate until its own merge.
    curve(LEFT, project(177), essex, NAVY, 22)
    curve(LEFT, project(206), essex, ROAD, 13)
    for lane in range(1, 6):
        for side in ("west", "east"):
            west = side == "west"
            left = (
                ("Fremont" if lane == 3 else f"I-80 W{lane}")
                if west
                else f"I-80 E{lane}"
            )
            right = (
                f"Meter {(1, 4, 7, 11, 14)[lane - 1]}"
                if west
                else (
                    "I-580" if lane == 4 else "I-880" if lane == 5 else f"I-80 E{lane}"
                )
            )
            app.text(131, track(LEFT, side, lane), left, 13, TEXT, True, "e")
            app.text(1187, track(RIGHT, side, lane), right, 13, TEXT, True)
    app.text(131, 539, "Essex", 13, TEXT, True, "e")
    app.text(151, 382, "←  WEST", 14, PAPER, True)
    app.text(1150, 382, "EAST  →", 14, PAPER, True, "e")
    app.text(
        660,
        382,
        "Five lanes each way    ·    Selected connections    ·    Estimated geometry",
        14,
        TEXT,
        False,
        "center",
    )
    # The SF gate controls every westbound discharge. Only the E3
    # reservoir at the Oakland end has the three-place admission cap.
    r = sample["receiver"]
    gate = project(1355)
    app.box(OAK, EAST + 40 - 7, gate - OAK, 14, ZONE)
    for x, y, h, opened in (
        (project(240), 242, 132, sample["west_open"]),
        (gate, EAST + 26, 28, r["open"]),
    ):
        app.box(x - 2, y, 4, h, CYAN if opened else STOPPED)
    for v in sorted(sample["vehicles"], key=lambda v: v["slot"] == frame.slot):
        slot = v["slot"]
        trip = frame.trips[slot]
        front = point(v, layout, trip, v["x"])
        rear = point(v, layout, trip, v["x"] - v["length"])
        if len(v["lanes"]) > 1:
            for lane in v["lanes"]:
                x = front[0]
                if v["direction"] == "west":
                    y = track(x, "west", lane)
                else:
                    y = essex(x) if lane == 3 else track(x, "east", lane + 1)
                left, right = sorted([rear[0], front[0]])
                app.view.create_rectangle(
                    app.px(left - 1),
                    app.px(y - 7),
                    app.px(right + 1),
                    app.px(y + 7),
                    outline=CYAN,
                    width=max(1, app.px(1.6)),
                )
        color = (
            GOLD
            if slot == frame.slot
            else STOPPED
            if v["stopped"]
            else TRUCK
            if v["kind"] == "truck"
            else CAR
        )
        line([rear, front], color, 9)
        if slot == frame.slot:
            x, y = front
            app.view.create_oval(
                app.px(x - 11),
                app.px(y - 11),
                app.px(x + 11),
                app.px(y + 11),
                outline=GOLD,
                width=max(1, app.px(2)),
            )
    app.text(
        45,
        562,
        "SF gate    " + ("Open" if sample["west_open"] else "Closed to 800"),
        14,
        CYAN if sample["west_open"] else STOPPED,
        True,
    )
    app.text(
        1274,
        562,
        "Oakland E3    " + ("Open" if r["open"] else f"Closed to {east_release}"),
        14,
        CYAN if r["open"] else STOPPED,
        True,
        "e",
    )
