"""Draw both merge samples at a shared scale, using vehicle fronts in map units."""

from east_flow import DECK_END, DECK_START, LENGTH, MERGE_END
from native_merge_study import body
from replay_demo import CYAN, INK, MINT, NAVY, PAPER
from report_canvas import SLATE, SOFT, TEAL

CAR = "#ffcf69"
TRUCK = "#8edcff"
ASPHALT = "#243e4c"
START, END = 95, 787
SCALE = 2.0
SPAN = (END - START) / SCALE


def camera(sample):
    focus = body(sample, 0) or body(sample, 1)
    x = (
        focus["x"]
        if focus
        else max((v["x"] for v in sample["vehicles"]), default=LENGTH)
    )
    return max(0, min(x - 205, LENGTH + 28 - SPAN))


def road(view, sample, top, origin, title):
    def px(x):
        return START + (x - origin) * SCALE

    def strip(left, right, y, h, color):
        a, b = max(START, left), min(END, right)
        if a < b:
            view.box(a, y, b - a, h, color)

    t = view.text
    t(24, top + 15, title, 18, INK, True)
    t(
        END,
        top + 15,
        f"{origin:.0f} – {origin + SPAN:.0f}   map units   →",
        14,
        SLATE,
        False,
        "e",
    )
    y = top + 37
    view.box(24, y, END - 24, 132, SOFT)
    view.box(24, y, START - 24, 132, NAVY)
    for i in range(3):
        t(
            58,
            y + i * 44 + 22,
            "Ramp 3" if i == 2 else f"Lane {i + 1}",
            14,
            PAPER,
            True,
            "center",
        )
    view.box(START, y, END - START, 88, ASPHALT)
    strip(START, px(MERGE_END), y + 88, 44, ASPHALT)
    if START + 10 < px(MERGE_END) < END - 10:
        strip(px(MERGE_END) - 2, px(MERGE_END) + 1, y + 88, 44, PAPER)
    if px(MERGE_END) < END - 200:
        t(END - 14, y + 110, "Ramp ends · merge into 2", 14, INK, True, "e")
    for i in range(int(origin // 18), int((origin + SPAN) // 18) + 1):
        left = px(i * 18)
        strip(left, left + 18, y + 43, 2, "#aec6c9")
        strip(left, min(left + 18, px(MERGE_END)), y + 87, 2, "#aec6c9")
    for x in (DECK_START, DECK_END, LENGTH):
        strip(px(x), px(x) + 3, y, 88, MINT)
    for v in sample["vehicles"]:
        right = px(v["x"])
        left = right - v["length"] * SCALE
        cy = y + 22 + v["y"] * 44 / 24
        if len(v["lanes"]) == 2:
            for lane in v["lanes"]:
                row = y + (lane - 1) * 44 + 22
                for offset in (-17, 14):
                    strip(left - 5, right + 5, row + offset, 3, CYAN)
                for edge in (left - 5, right + 2):
                    strip(edge, edge + 3, row - 17, 34, CYAN)
        color = {0: CAR, 1: TRUCK}.get(v["slot"], PAPER)
        strip(left, right, cy - 10, 20, color)
        strip(right - 9, right - 5, cy - 8, 16, NAVY)
        if v["slot"] in (0, 1) and left >= START and right <= END:
            t((left + right) / 2 - 4, cy, str(v["slot"]), 13, NAVY, True, "center")


def overview(view, sample, values):
    def x(pos):
        return 109 + 642 * min(pos, LENGTH) / LENGTH

    t = view.text
    t(24, 676, "Across the crossing", 18, INK, True)
    t(END, 676, "Vehicle fronts   /   Rust", 14, SLATE, False, "e")
    for a, b, label in (
        (0, DECK_START, "Approach"),
        (DECK_START, DECK_END, "Deck"),
        (DECK_END, LENGTH, "Exit"),
    ):
        t((x(a) + x(b)) / 2, 713, label, 14, SLATE, True, "center")
    for i, (label, color) in enumerate((("Car 0", CAR), ("Truck 1", TRUCK))):
        y = 745 + i * 40
        t(24, y, label, 15, INK, True)
        view.box(x(0), y - 7, 642, 14, SLATE)
        for pos in (DECK_START, DECK_END):
            view.box(x(pos), y - 7, 2, 14, PAPER)
        if v := body(sample, i):
            right = x(v["x"])
            view.box(x(0), y - 5, right - x(0), 10, color)
            view.box(right - 2, y - 10, 4, 20, NAVY)
        elif values[("car_exit", "truck_exit")[i]] >= 0:
            view.box(x(0), y - 7, 642, 14, TEAL)
            t(766, y, "✓", 17, TEAL, True)
    t(24, 836, "←  →   Step once       Space   Play or pause", 15, SLATE, True)
    t(END, 836, "Synthetic eastbound traffic", 14, SLATE, False, "e")
