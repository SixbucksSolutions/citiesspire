"""Project a recorded crossing and its pre-move travel limit. No routing or motion."""

from dataclasses import dataclass

from comparison_window import GOLD
from native_corridor_map import DIVIDER, ROAD, STOPPED, TEXT, smooth
from native_day_study import STEPS
from native_trip_reference import GAP
from replay_demo import NAVY, PAPER

SF, ISLAND_W, ISLAND_E, OAK = 372, 615, 705, 948
TRACK = 264
AHEAD = "#86bfdb"
ROOM = "#48a7ac"


def _line(c, points, color, width):
    c.view.create_line(
        *(c.px(n) for point in points for n in point),
        fill=color,
        width=max(1, c.px(width)),
    )


@dataclass(frozen=True)
class _Arm:
    """Trace a connection outward from its deck junction, in either direction."""

    joint: int
    tip: int
    rise: float
    label: str

    def point(self, t):
        return self.joint + t * (self.tip - self.joint), TRACK + self.rise * smooth(
            1.4 * t
        )

    def draw(self, c, color, width, start=0, end=1):
        if start != end:
            _line(
                c,
                [self.point(start + (end - start) * i / 32) for i in range(33)],
                color,
                width,
            )


def _connections(net, lane, west):
    """Show all and only the branches attached to this one nominal deck lane."""
    paths = [p for p, n in zip(net["paths"], net["lanes"], strict=True) if n == lane]
    arms = {}
    oak = []
    for path in paths:
        left, right = (path[-1], path[0]) if west else (path[0], path[-1])
        for link in (left, right):
            key = net["links"][link]["key"]
            if ".ybi." in key:
                entry = key.endswith(".entry")
                joint, tip = (ISLAND_W, 646) if entry == west else (ISLAND_E, 674)
                arms[link] = _Arm(
                    joint, tip, -34 if west else 34, "Entry" if entry else "Exit"
                )
            elif link == left:
                if ".ramp." in key:
                    arms[link] = _Arm(
                        SF,
                        198,
                        -35 if west else 35,
                        "Fremont / Folsom" if west else "Essex St",
                    )
                else:
                    arms[link] = _Arm(SF, 198, 0, "I-80")
            elif link not in oak:
                oak.append(link)
    for i, link in enumerate(oak):
        key = net["links"][link]["key"]
        num = key.split(".")[-1]
        name = (
            "Meter"
            if west
            else "I-880"
            if ".branch." in key
            else "I-580"
            if ".ramp." in key
            else "I-80"
        )
        rise = (i - (len(oak) - 1) / 2) * 23
        arms[link] = _Arm(
            OAK, 1122, rise, f"{name} {num}" if west else f"{name}   ·   Lane {num}"
        )
    return arms


def _marker(c, position, west):
    x, y = position
    c.view.create_oval(
        c.px(x - 14),
        c.px(y - 14),
        c.px(x + 14),
        c.px(y + 14),
        fill=GOLD,
        outline=NAVY,
        width=max(1, c.px(3)),
    )
    sign = -1 if west else 1
    _line(c, [(x - sign * 3, y - 5), (x + sign * 3, y), (x - sign * 3, y + 5)], NAVY, 3)


def _route(c, trip, index):
    frame = trip.frames[index]
    west = trip.side == "west"
    lane = trip.network["lanes"][trip.birth["route"]]
    arms = _connections(trip.network, lane, west)
    start, end = arms[trip.path[0]], arms[trip.path[-1]]
    after = frame["after"]
    distance = trip.offsets[after[0]] + after[2] if after else 0
    if frame["event"] == "exit":
        distance = trip.length_mm
    c.text(
        44,
        170,
        f"←   Westbound    /    W{lane}" if west else f"Eastbound    /    E{lane}   →",
        19,
        PAPER,
        True,
    )
    c.text(
        660,
        170,
        "Selected lane and connections    ·    Schematic",
        15,
        TEXT,
        False,
        "center",
    )
    progress = f"{min(distance, trip.length_mm) / 1000:,.1f}  /  {trip.length_mm / 1000:,.1f} m"
    status = (
        "Waiting off map"
        if frame["event"] == "wait"
        else "Arrived"
        if not after
        else "Rear clearing"
        if distance >= trip.length_mm
        else "Front"
    )
    c.text(1276, 170, f"{status}    {progress}", 17, GOLD, True, "e")
    for x, label in (
        (44, "SAN FRANCISCO"),
        (493, "WEST SPAN"),
        (660, "YERBA BUENA ISLAND"),
        (827, "EAST SPAN"),
        (1276, "OAKLAND"),
    ):
        c.text(
            x,
            201,
            label,
            14,
            TEXT,
            True,
            "w" if x == 44 else "e" if x == 1276 else "center",
        )
    for x in (SF, ISLAND_W, ISLAND_E, OAK):
        c.box(x - 1, 217, 2, 86, DIVIDER)
    _line(c, [(SF, TRACK), (OAK, TRACK)], ROAD, 14)
    for arm in arms.values():
        arm.draw(c, ROAD, 14)
        x, y = arm.point(1)
        if arm.joint in (ISLAND_W, ISLAND_E):
            x = arm.joint + (-14 if x < 660 else 14)
        else:
            x += -21 if x < 660 else 21
        selected = arm in (start, end)
        c.text(
            x,
            y,
            arm.label,
            15,
            PAPER if selected else TEXT,
            selected,
            "e" if x < 660 else "w",
        )

    # Shore links have different scales from the deck. Group Oakland's
    # gain, split and outlet into one continuous arm, using their real lengths.
    entry = trip.offsets[1]
    leave = next(
        offset
        for offset, link in zip(trip.offsets[1:], trip.path[1:], strict=True)
        if ".deck." not in trip.network["links"][link]["key"]
    )
    approach = max(0, 1 - distance / entry)
    span = min(1, max(0, (distance - entry) / (leave - entry)))
    outlet = min(1, max(0, (distance - leave) / (trip.length_mm - leave)))
    deck = (start.joint + span * (end.joint - start.joint), TRACK)
    start.draw(c, AHEAD, 6, 0, approach)
    start.draw(c, GOLD, 6, approach, 1)
    _line(c, [(start.joint, TRACK), deck], GOLD, 6)
    _line(c, [deck, (end.joint, TRACK)], AHEAD, 6)
    end.draw(c, GOLD, 6, 0, outlet)
    end.draw(c, AHEAD, 6, outlet, 1)
    if after:
        point = (
            start.point(approach) if approach else end.point(outlet) if outlet else deck
        )
        _marker(c, point, west)
    for x, color, label in (
        (431, GOLD, "Covered"),
        (598, AHEAD, "Ahead"),
        (749, ROAD, "Other connection"),
    ):
        c.box(x, 318, 30, 6, color)
        c.text(x + 40, 320, label, 14, TEXT)
    c.box(44, 343, 1232, 1, DIVIDER)
    c.box(395, 363, 1, 114, DIVIDER)
    if frame["event"] == "wait":
        _waiting(c, index, trip.holds["Admitted"], start.label)
    elif frame["event"] == "exit":
        _arrived(c, trip, entry, leave, end.label)
    else:
        _closeup(c, trip, frame)


def _waiting(c, index, admitted, source):
    c.text(44, 370, "Waiting to enter", 18, PAPER, True)
    c.text(44, 416, f"Admission in {(admitted - index) / STEPS:.2f} s", 23, GOLD, True)
    c.text(44, 464, f"Off map    ·    {source}", 16, TEXT)
    c.text(420, 370, "Recorded wait", 16, PAPER, True)
    c.text(1276, 370, f"{index:,} of {admitted:,} steps elapsed", 16, TEXT, True, "e")
    width = 840 * index / admitted
    c.box(428, 412, 840, 14, ROAD)
    c.box(428, 412, width, 14, GOLD)
    if admitted <= 48:
        for step in range(1, admitted):
            c.box(427 + 840 * step / admitted, 412, 2, 14, NAVY)
    c.box(425 + width, 403, 6, 32, GOLD)
    c.text(420, 464, "Request", 15, TEXT)
    c.text(1276, 464, "Admission", 15, TEXT, False, "e")


def _arrived(c, trip, entry, leave, destination):
    c.text(44, 370, "Rear clear of last link", 18, PAPER, True)
    c.text(44, 416, destination, 23, GOLD, True)
    c.text(44, 464, f"{len(trip.path)} links    ·    Fixed route", 16, TEXT)
    c.text(420, 370, "Distance by section", 16, PAPER, True)
    sections = (
        ("Entry", entry),
        ("Deck", leave - entry),
        ("Exit", trip.length_mm - leave),
    )
    x = 420
    for label, length in reversed(sections) if trip.side == "west" else sections:
        width = 856 * length / trip.length_mm
        c.box(x, 408, width - 2, 22, GOLD if label == "Deck" else AHEAD)
        c.text(
            x + width / 2,
            464,
            f"{label}   ·   {length / 1000:,.0f} m"
            if width >= 140
            else f"{length / 1000:,.0f} m",
            15,
            TEXT,
            True,
            "center",
        )
        x += width


def _body(c, front, direction, truck):
    """Top-down silhouette at the same longitudinal scale as the ruler."""
    rear = front - direction * (12 if truck else 4.5) * 19

    def panel(a, b, y, h, color):
        c.box(min(a, b), y, abs(b - a), h, color)

    if truck:
        panel(rear, front - direction * 49, 405, 33, GOLD)
        panel(front - direction * 45, front, 407, 29, GOLD)
    else:
        panel(rear, front, 406, 31, GOLD)
        panel(rear + direction * 11, rear + direction * 19, 410, 23, ROAD)
    panel(front - direction * 22, front - direction * 12, 410, 23, ROAD)


def _closeup(c, trip, frame):
    c.text(44, 370, f"One movement    /    1/{STEPS} s", 18, PAPER, True)
    reason = frame["reason"]
    limit = frame["limit_mm"]
    room = limit - frame["before"][2] if limit is not None else None
    moved = frame["after"][3]
    leader = frame["leader_slot"]
    cause = {
        "seam": "Entry to next link pending",
        "leader": "Leader",
        "receiver": "Next link",
        "crossing": "Junction clearance",
        "terminal": "Exit meter",
        "reserved": "Exit reserved",
    }[reason]
    if leader is not None:
        cause += f"    ·    Slot {leader:,}"
    c.box(44, 400, 12, 10, ROOM)
    c.text(66, 405, "Travel available", 16, TEXT)
    c.text(
        372,
        405,
        f"{room / 1000:,.3f} m" if room is not None else "Reserved",
        19,
        PAPER,
        True,
        "e",
    )
    c.box(44, 430, 12, 10, GOLD)
    c.text(66, 435, "Moved", 16, TEXT)
    c.text(372, 435, f"{moved / 1000:.3f} m", 19, GOLD, True, "e")
    c.text(44, 470, cause, 16, PAPER, True)
    c.text(420, 370, "Front before movement    ·    Next 30 m", 16, PAPER, True)
    # Only a same-lane leader gives an exact rear. At a merge, the
    # receiver's clearance may have been clipped to the link boundary.
    rear = room + GAP if reason == "leader" and room is not None else None
    if rear is not None:
        detail = f"Bumper gap after move    {(rear - moved) / 1000:,.3f} m"
    elif room is None:
        detail = "Exit reserved at cruising speed"
    else:
        detail = "Limit beyond view" if room > 30000 else "Travel limit in view"
    c.text(1276, 370, detail, 16, TEXT, True, "e")
    west = trip.side == "west"
    direction = -1 if west else 1
    front = 1014 if west else 682
    c.box(420, 396, 856, 51, ROAD)
    _body(c, front, direction, trip.birth["class"] == "truck")

    def x(mm):
        return front + direction * 19 * mm / 1000

    if room is not None:
        edge = x(min(30000, room))
        c.box(min(front, edge), 414, abs(front - edge), 15, ROOM)
        if room <= 30000:
            c.box(edge - 2, 397, 4, 49, STOPPED)
    if moved:
        c.box(min(front, x(moved)), 417, abs(x(moved) - front), 9, GOLD)
    rear_x = x(rear) if rear is not None and rear <= 30000 else None
    if rear_x is not None:
        c.box(rear_x - 2, 400, 4, 55, PAPER)
        c.text(rear_x, 470, "Rear", 14, PAPER, True, "center")
    for m in range(0, 31, 5):
        pos = x(m * 1000)
        if rear_x is not None and abs(rear_x - pos) < 37:
            continue
        c.box(pos - 1, 447, 2, 8, DIVIDER)
        c.text(pos, 470, f"{m} m", 14, TEXT, True, "center")


def draw_map(canvas, trip, index):
    """The map shows the committed front. The ruler explains that step's input."""
    canvas.box(24, 144, 1272, 353, NAVY)
    _route(canvas, trip, index)
