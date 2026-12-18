"""Native map overlays for road readings and matched morning comparisons."""

from motion import STEPS
from traffic import RUN_LENGTH

INK = "#102f39"
NAVY = "#102732"
PAPER = "#fcfbf6"
TEAL = "#007a70"
MUTED = "#51696e"
LINE = "#d5dfda"
PALE = "#edf4ef"

ROAD_NAMES = {
    "us101": "US-101 approach",
    "i280": "I-280 approach",
    "surface": "Surface road",
    "freeway": "Freeway",
    "bridge": "Bay Bridge",
}


def _panel(app, title):
    app.box(29, 134, 340, 470, "#768c87")
    app.box(25, 130, 340, 470, PAPER, LINE)
    app.box(25, 130, 340, 43, NAVY)
    app.label(43, 151, title, 15, PAPER, "bold")
    app.box(304, 137, 53, 29, "#294751")
    app.label(330, 151, "Close", 12, PAPER, anchor="center")
    app.hit(304, 137, 53, 29, "close_inspector")


def _rule(app, y):
    app.box(43, y, 304, 1, LINE)


def draw_inspector(app):
    """Paint the selected road using the same reading as the visible vehicles."""
    road = app.selected_road
    if app.comparing or not isinstance(road, str) or road not in ROAD_NAMES:
        return
    reading = app.reading.roads[road]
    _panel(app, "ROAD INSPECTOR")
    app.label(43, 198, ROAD_NAMES[road], 23, INK, "bold")
    app.label(43, 224, "Live road sample", 13, MUTED)
    app.label(43, 258, str(reading.stopped), 30, TEAL, "bold")
    app.label(126, 258, f"/ {reading.onmap}", 24, INK)
    app.label(43, 287, "Stopped now / on road", 14, MUTED)
    _rule(app, 305)

    speed = "—" if reading.speed is None else f"{reading.speed:.2f}"
    app.label(43, 334, speed, 27, TEAL, "bold")
    app.label(151, 336, "map px / substep", 14, MUTED)
    app.label(43, 363, "Mean speed · last 5 ticks", 14, INK)
    if reading.speed is None:
        app.label(43, 385, "No recent vehicle samples", 12, MUTED)
    _rule(app, 399)

    app.label(43, 427, f"{reading.wait:,.1f}", 27, INK, "bold")
    app.label(43, 455, "Cumulative wait · vehicle-ticks", 14, MUTED)
    _rule(app, 474)

    app.label(43, 503, f"{reading.completed:,}", 27, TEAL, "bold")
    app.label(43, 531, "Trips via this road, finished at bridge", 13, MUTED)
    app.box(26, 553, 338, 46, PALE)
    app.label(43, 568, "Road measures exclude off-map vehicles.", 12, MUTED)
    app.label(43, 586, f"{STEPS} stopped samples = 1 vehicle-tick.", 12, MUTED)


def draw_comparison(app):
    """Compare the fixed morning only when both runs have matching demand."""
    if not app.comparing:
        return
    _panel(app, "SAME MORNING")
    app.label(43, 196, f"Compare ticks 1–{RUN_LENGTH}", 17, INK, "bold")
    if app.baseline is None:
        app.label(43, 243, "Finish a reference run", 20, INK, "bold")
        app.label(43, 277, f"Complete tick {RUN_LENGTH}, then Restart.", 14, MUTED)
        app.label(43, 302, "Try another road strategy with", 14, MUTED)
        app.label(43, 324, "the same demand and compare here.", 14, MUTED)
        return
    if app.city.tick != RUN_LENGTH:
        app.label(43, 243, "Finish the current run", 20, INK, "bold")
        app.label(43, 277, "The reference morning is saved.", 14, MUTED)
        app.label(43, 302, f"Complete tick {RUN_LENGTH} to compare", 14, MUTED)
        app.label(43, 324, "the same interval in both runs.", 14, MUTED)
        return
    if not app.matched:
        app.label(43, 243, "Demand does not match", 20, INK, "bold")
        app.label(43, 277, "These runs requested different trips.", 14, MUTED)
        app.label(43, 302, "Use the same seed and demand", 14, MUTED)
        app.label(43, 324, "to compare the traffic strategies.", 14, MUTED)
        return

    reference, current = app.baseline, app.reading
    for x, title, strategy in (
        (118, "REFERENCE", app.baseline_label),
        (281, "CURRENT", app.run_label),
    ):
        app.label(x, 226, title, 12, TEAL, "bold", "center")
        app.label(x, 247, strategy, 12, INK, anchor="center")
    _rule(app, 262)
    for y, title, field in (
        (286, "Completed trips", "completed"),
        (332, "Wait · vehicle-ticks, incl. off map", "wait"),
    ):
        for x, reading in ((118, reference), (281, current)):
            value = getattr(reading, field)
            text = f"{value:,.1f}" if field == "wait" else f"{value:,}"
            app.label(x, y, text, 24, INK, "bold", "center")
        app.label(195, y + 23, title, 12, MUTED, anchor="center")
    _rule(app, 371)
    app.label(43, 390, "Where waiting accumulated", 14, INK, "bold")
    app.label(43, 412, "Vehicle-ticks", 11, MUTED)
    for x, title in ((221, "Ref"), (281, "Now"), (347, "Change")):
        app.label(x, 412, title, 11, MUTED, anchor="e")
    rows = [
        (ROAD_NAMES[road], reference.roads[road].wait, current.roads[road].wait)
        for road in ROAD_NAMES
    ]
    rows.append(("Off map", reference.offmap_wait, current.offmap_wait))
    for index, (name, before, after) in enumerate(rows):
        y = 435 + index * 22
        if index % 2 == 0:
            app.box(34, y - 10, 322, 22, PALE)
        app.label(43, y, name, 12, INK)
        app.label(221, y, f"{before:,.1f}", 12, INK, anchor="e")
        app.label(281, y, f"{after:,.1f}", 12, INK, anchor="e")
        app.label(347, y, f"{after - before:+,.1f}", 12, INK, anchor="e")
    app.label(43, 577, "Change = current − reference. Less is better.", 12, MUTED)
