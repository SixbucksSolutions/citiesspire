"""Measured eastbound lane close-up for the incident experiment.

Vehicle lengths, gaps and obstacle positions share one longitudinal scale.
The drawing consumes simulation samples; it never changes traffic state.
"""

from corridor import LENGTHS
from incident import BLOCK_END, BLOCK_START
from incident_panel import display_pose

INK = "#102f39"
PAPER = "#fcfbf6"
MUTED = "#51696e"
TEAL = "#007a70"
GOLD = "#ffbd4a"
ROAD = "#233f49"
EDGE = "#b5c8c7"
RED = "#ff6259"


def _line(app, *coords, **options):
    app.view.create_line(
        *(app.px(value) for value in coords), tags=("ui", "overlay"), **options
    )


def _polygon(app, *coords, **options):
    app.view.create_polygon(
        *(app.px(value) for value in coords), tags=("ui", "overlay"), **options
    )


def draw_lanes(app):
    """Draw the compact inset after map traffic and below inspection cards."""
    previous_overlay = getattr(app, "drawing_overlay", False)
    previous_items = set(app.view.find_all())
    app.drawing_overlay = True
    try:
        _draw(app)
    finally:
        for item in set(app.view.find_all()) - previous_items:
            app.view.addtag_withtag("lanes", item)
        app.drawing_overlay = previous_overlay


def _draw(app):
    app.box(24, 605, 912, 203, PAPER, "#d5dfda")
    app.box(24, 605, 5, 203, TEAL)
    app.label(44, 628, "EASTBOUND  /  LANE CLOSE-UP", 15, INK, "bold")
    active = bool(getattr(app.sample, "blocked", False))
    pending = bool(getattr(app.flow, "requested", False)) and not active
    state = (
        "CLEARANCE PENDING"
        if active and not app.flow.requested
        else "RIGHT LANE CLOSED"
        if active
        else "CLOSURE PENDING"
        if pending
        else "BOTH LANES OPEN"
    )
    app.label(916, 628, state, 12, "#a33c25" if active else TEAL, "bold", "e")
    app.label(44, 651, "US-101 approach", 12, MUTED)
    app.label(916, 651, "Bridge entry  →", 12, MUTED, anchor="e")

    left, right = 124, 916
    factor = (right - left) / LENGTHS["freeway"]

    def position(distance):
        return left + max(0, min(LENGTHS["freeway"], distance)) * factor

    app.label(44, 694, "LEFT", 11, TEAL, "bold")
    app.label(44, 743, "RIGHT", 11, MUTED, "bold")
    app.box(left, 668, right - left, 100, ROAD)
    for y in (668, 768):
        _line(app, left, y, right, y, fill=EDGE, width=max(1, app.px(2)))
    _line(
        app,
        left,
        718,
        right,
        718,
        fill=EDGE,
        width=max(1, app.px(1)),
        dash=(app.px(13), app.px(12)),
    )
    # Quiet arrows remain visible beneath the traffic stream.
    for x in (left + 36, left + 290, right - 38):
        for y in (693, 743):
            _line(app, x - 12, y, x + 12, y, fill="#526c74", width=app.px(2))
            _polygon(app, x + 12, y, x + 5, y - 4, x + 5, y + 4, fill="#526c74")

    if active:
        start, end = position(BLOCK_START), position(BLOCK_END)
        app.box(start, 724, end - start, 38, "#5b4c3c")
        # A contained work area: no cone is drawn outside the real blockage.
        for x in range(round(start) + 5, round(end) - 3, 15):
            _polygon(app, x, 727, x - 4, 736, x + 4, 736, fill=GOLD)
            _line(app, x - 2, 733, x + 2, 733, fill=PAPER, width=app.px(2))
        if end - start > 54:
            app.label((start + end) / 2, 751, "WORK", 10, GOLD, "bold", "center")

    for identity, (road, body) in app.sample.bodies.items():
        if road != "freeway":
            continue
        front, rear, lateral = display_pose(app, body)
        if front < 0 or rear > LENGTHS["freeway"]:
            continue
        x0, x1 = position(rear), position(front)
        assert lateral is not None
        y = 693 + max(0, min(1, lateral)) * 50
        truck = body.trip.kind == "truck"
        tracked = identity == getattr(app, "tracked_id", None)
        if tracked:
            app.box(x0 - 3, y - 12, x1 - x0 + 6, 24, "#37655f", "#84e4c0")
        app.box(x0, y - 8, x1 - x0, 16, GOLD if truck else PAPER, INK)
        if truck:
            # Trailer and cab retain the same measured total footprint.
            cab = x1 - (x1 - x0) * 0.25
            _line(app, cab, y - 8, cab, y + 8, fill=ROAD, width=max(1, app.px(2)))
            app.box(cab + 2, y - 5, max(0, x1 - cab - 5), 10, "#6b654e")
        else:
            app.box(x0 + (x1 - x0) * 0.55, y - 5, (x1 - x0) * 0.23, 10, "#8ba4ab")
        if body.speed == 0:
            for light_y in (y - 7, y + 4):
                app.box(x0, light_y, min(3, x1 - x0), 3, RED)
        if tracked:
            app.label(
                (x0 + x1) / 2, y - 18, f"#{body.trip.slot}", 10, PAPER, "bold", "center"
            )

    app.label(44, 790, "True relative lengths & spacing", 11, MUTED)
    app.label(
        916,
        790,
        "White cars   ·   Gold trucks   ·   Red brake lights",
        11,
        MUTED,
        anchor="e",
    )
