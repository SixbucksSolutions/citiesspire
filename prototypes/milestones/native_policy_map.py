"""Two westbound recordings on one clock and one longitudinal scale."""

from itertools import batched

from comparison_window import GOLD
from native_corridor_map import DIVIDER, ROAD, TEXT, TRUCK, ZONE, smooth
from native_day_study import STEPS
from replay_demo import CYAN, NAVY, PAPER

LEFT, RIGHT = 324, 1276
SPAN = 120_000  # mm in the close-up, including room to pull ahead and return
SCALE = (RIGHT - LEFT) / SPAN
MPH = STEPS * 3600 / 1_609_344


def _deck(net):
    """Index parallel links by lane number and distance from the Oakland joint."""
    deck = {}
    offsets = {}
    for link, road in enumerate(net["links"]):
        if ".deck." in road["key"]:
            _, _, lane, _, part = road["key"].split(".")
            deck[link] = int(lane[1:]), int(part)
            offsets[int(part)] = road["length_mm"]
    links = {
        link: (lane, sum(length for n, length in offsets.items() if n < part))
        for link, (lane, part) in deck.items()
    }
    return links, sum(offsets.values())


def _vehicle(c, x, y, truck=False):
    """The recorded front is at the left edge. Widths across lanes are schematic."""
    width = (12_000 if truck else 4_500) * SCALE
    if truck:
        c.box(x, y - 10, 20, 20, TRUCK)
        c.box(x + 22, y - 12, width - 22, 24, TRUCK)
        c.box(x + 4, y - 8, 5, 16, ROAD)
        c.box(x + 26, y - 9, width - 30, 2, PAPER)
    else:
        c.box(x, y - 9, width, 18, GOLD)
        c.box(x + 8, y - 7, 7, 14, ROAD)
        c.box(x + width - 11, y - 7, 5, 14, ROAD)


def _held(c, x, y):
    width = 4_500 * SCALE
    c.box(x - 2, y - 15, width + 4, 30, CYAN)
    c.box(x, y - 13, width, 26, ZONE)


def _camera(deck, length, cases, tick):
    """Frame both cars and any recorded truck, keeping the same scale throughout."""
    if not cases[1].events:
        return None
    cars = []
    trucks = []
    for case in cases:
        car = case.poses.get(tick)
        if not car or car[0] not in deck:
            return None
        cars.append(deck[car[0]][1] + car[1])
        truck = case.truck.get(tick)
        if truck and truck[1] in deck:
            trucks.append(deck[truck[1]][1] + truck[2])
    # Follow the pair of cars so the camera doesn't jump whenever the truck
    # recording starts or ends. Fit the longest body and both deck boundaries.
    fronts = cars + trucks
    low = max(0, max(fronts) + 4_000 - SPAN)
    high = min(length - SPAN, min(fronts) - 12_000)
    if high < low:
        return None
    return max(low, min(high, sum(cars) / 2 - SPAN / 2))


def _lanes(c, case, tick, deck, lanes, origin, top):
    def x(mm):
        return RIGHT - (mm - origin) * SCALE

    def y(lane):
        return top + 49 + lanes.index(lane) * 40

    link, front, speed = case.poses[tick]
    lane, offset = deck[link]
    car_x, car_y = x(offset + front), y(lane)
    c.box(LEFT, top + 29, RIGHT - LEFT, 80, ROAD)
    for n in lanes:
        c.text(LEFT - 14, y(n), f"W{n}", 16, PAPER, True, "e")
    for mm in range(int(origin // 5000 + 1) * 5000, int(origin + SPAN), 5000):
        edge = x(mm)
        c.box(edge, top + 68, min(24, RIGHT - edge), 2, TEXT)
        c.box(edge, top + 109, 1, 6, DIVIDER)

    status, color = f"Lane W{lane}", TEXT
    for start, finish in batched(case.events, 2, strict=True):
        if start[0] <= tick < finish[0]:
            source, target = (deck[k][0] for k in start[2:4])
            for n in (source, target):
                _held(c, car_x, y(n))
            # Only the lateral animation is interpolated. Both reservations
            # persist until the actual finish event, even near the target.
            progress = (tick - start[0]) / (finish[0] - start[0])
            car_y = y(source) + (y(target) - y(source)) * smooth(progress)
            status, color = f"W{source} → W{target}    ·    Both held", CYAN
            break
    c.text(44, top + 88, status, 16, color, True)
    c.text(44, top + 53, f"{speed * MPH:.1f} mph", 22, GOLD, True)
    c.text(
        LEFT, top + 9, f"Car front    {(offset + front) / 1000:,.1f} m", 16, GOLD, True
    )
    truck = case.truck.get(tick)
    if truck and truck[1] in deck:
        slot, road, pos, velocity = truck
        n, base = deck[road]
        _vehicle(c, x(base + pos), y(n), truck=True)
        c.text(
            RIGHT,
            top + 9,
            f"Truck {slot:,}    ·    {velocity * MPH:.1f} mph",
            16,
            TRUCK,
            True,
            "e",
        )
    else:
        c.text(RIGHT, top + 9, "Only the selected car is shown", 15, TEXT, False, "e")
    _vehicle(c, car_x, car_y)


def _strip(c, net, case, tick, top):
    """Use the selected path's real distances, including island endpoints."""
    path = net["paths"][case.focus[8]]
    roads = [net["links"][link] for link in path]
    length = sum(r["length_mm"] for r in roads)
    start = "Island entry" if ".ybi." in roads[0]["key"] else "Oakland"
    end = "Island exit" if ".ybi." in roads[-1]["key"] else "San Francisco"
    pose = case.poses.get(tick)
    distance = 0
    detail = ""
    if tick < case.focus[0]:
        state = "Before request"
    elif tick < case.focus[1]:
        state = "Waiting off map"
    elif tick >= case.focus[2]:
        state, distance = "Rear cleared", length
        detail = f"Trip    {(case.focus[2] + 1 - case.focus[0]) / STEPS:,.2f} s"
    elif pose:
        link, front, speed = pose
        # A borrowed lane covers the same deck part as the nominal path.
        key = net["links"][link]["key"]
        for road in roads:
            if road["key"] == key or (
                ".deck." in key and road["key"].endswith(".part." + key.split(".")[-1])
            ):
                break
            distance += road["length_mm"]
        distance += front
        state = "Rear clearing" if distance >= length else "On route"
        detail = f"{speed * MPH:.1f} mph"
    else:
        c.text(44, top + 56, "No recorded pose", 17, TEXT, True)
        return
    c.text(44, top + 53, state, 19, GOLD, True)
    c.text(44, top + 88, detail, 16, TEXT)
    c.text(LEFT, top + 27, end, 16, PAPER, True)
    c.text(RIGHT, top + 27, start, 16, PAPER, True, "e")
    width = RIGHT - LEFT
    x = RIGHT - width * min(1, distance / length)
    c.box(LEFT, top + 53, width, 12, ROAD)
    c.box(x, top + 53, RIGHT - x, 12, GOLD)
    for d in (roads[0]["length_mm"], length - roads[-1]["length_mm"]):
        c.box(RIGHT - width * d / length, top + 50, 2, 18, NAVY)
    if pose and tick < case.focus[2]:
        c.box(x - 3, top + 45, 6, 28, PAPER)
    progress = f"{min(distance, length) / 1000:,.1f}  /  {length / 1000:,.1f} m"
    c.text((LEFT + RIGHT) / 2, top + 93, progress, 17, TEXT, True, "center")


def draw_map(canvas, study, tick):
    """Compare only the selected driver's matched mixed and permission runs."""
    c = canvas
    c.box(24, 144, 1272, 348, NAVY)
    cases = study.cases["mixed"], study.cases["toggle"]
    kind = "Truck" if cases[0].focus[7] else "Car"
    c.text(44, 167, f"←   Westbound    /    {kind} {study.slot:,}", 19, PAPER, True)
    deck, length = _deck(study.net)
    origin = _camera(deck, length, cases, tick)
    if origin is not None:
        for x, color, label in (
            (642, GOLD, "Selected car"),
            (814, TRUCK, "Truck being passed"),
            (1040, CYAN, "Both lanes reserved"),
        ):
            c.box(x, 162, 22, 10, color)
            c.text(x + 32, 167, label, 15, TEXT)
        c.text(44, 470, "From Oakland deck entry", 15, TEXT, True)
        for mm in range(int(origin // 10000 + 1) * 10000, int(origin + SPAN), 10000):
            x = RIGHT - (mm - origin) * SCALE
            if LEFT + 32 < x < RIGHT - 32:
                c.text(x, 470, f"{mm / 1000:,.0f} m", 14, TEXT, False, "center")
    else:
        c.text(RIGHT, 167, "Matched route progress", 16, TEXT, True, "e")
        c.text(
            44,
            470,
            "Gold shows distance covered    ·    Marks separate the approach, deck and exit",
            15,
            TEXT,
        )
    c.box(44, 189, 1232, 1, DIVIDER)
    c.box(44, 322, 1232, 1, DIVIDER)
    for case, label, top in zip(
        cases, ("Mixed", "Mixed + one"), (201, 335), strict=True
    ):
        c.text(44, top + 9, label, 19, PAPER, True)
        if origin is None:
            _strip(c, study.net, case, tick, top)
        else:
            event = min(cases[1].events, key=lambda e: abs(tick - e[0]))
            lanes = sorted(deck[link][0] for link in event[2:4])
            _lanes(c, case, tick, deck, lanes, origin, top)
