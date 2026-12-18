"""Inspect a recorded controller bulletin and a separate one-driver ETA test."""

from replay_demo import INK, MINT, MUTED, NAVY, PAPER, RUST, TEAL

BLUE = "#245a93"
LANES = {
    "freeway_left": "Freeway left",
    "freeway_right": "Freeway right",
    "surface": "Surface road",
}


def window_text(lo, hi):
    if hi is None:
        return f"≥ {lo} s"
    return f"{lo} s" if lo == hi else f"{lo}–{hi} s"


def value(n):
    return "—" if n is None else f"{n:.2f}"


class SignalReplay:
    """Selection and playback never change the simulated traffic."""

    def __init__(self, app):
        self.app = app
        self.timer = None
        self.index = 0
        self.selected = None

    @property
    def frames(self):
        return self.app.results["city"]["bulletins"]

    def reset(self):
        self.pause()
        self.index = 29
        cars = self.frames[self.index]["drivers"]
        self.selected = min(
            cars,
            key=lambda k: (
                cars[k]["outlook"] != "Waiting for green",
                cars[k]["distance"],
                cars[k]["slot"],
            ),
            default=None,
        )

    def pause(self):
        if self.timer is not None:
            self.app.root.after_cancel(self.timer)
            self.timer = None

    def advance(self):
        self.timer = None
        if self.app.future or self.app.error or not self.app.lab:
            return
        self.index += 1
        if (
            self.index < len(self.frames) - 1
            and self.selected in self.frames[self.index]["drivers"]
        ):
            self.timer = self.app.root.after(1000, self.advance)
        self.app.draw()

    def click(self, x, y):
        was_playing = self.timer is not None
        self.pause()
        if 80 <= y <= 122:
            if 503 <= x <= 595:
                self.index = max(0, self.index - 1)
            elif 605 <= x <= 695 and not was_playing:
                if self.index == len(self.frames) - 1:
                    self.reset()
                self.timer = self.app.root.after(1000, self.advance)
            elif 705 <= x <= 795:
                self.index = min(len(self.frames) - 1, self.index + 1)
            elif 806 <= x <= 908:
                cars = list(self.frames[self.index]["drivers"])
                if cars:
                    i = cars.index(self.selected) + 1 if self.selected in cars else 0
                    self.selected = cars[i % len(cars)]
            elif 919 <= x <= 1010:
                self.reset()
        elif 126 <= y < 157 and 30 <= x < 1010:
            self.index = (x - 30) * len(self.frames) // 980
            self.selected = None
        self.app.draw()

    def draw(self):
        app = self.app
        frame = self.frames[self.index]
        cars = frame["drivers"]
        if self.selected is None and cars:
            self.selected = next(iter(cars))
        app.text(
            30,
            101,
            f"City feed   /   Tick {frame['tick']}   /   Seed {app.seed}",
            21,
            INK,
            True,
        )
        for x, w, label in (
            (503, 92, "‹ Back"),
            (605, 90, "Pause" if self.timer else "Play"),
            (705, 90, "Step ›"),
            (806, 102, "Next driver"),
            (919, 91, "Reset"),
        ):
            app.box(x, 82, w, 38, TEAL if x == 605 else NAVY)
            app.text(x + w / 2, 101, label, 14, PAPER, True, "center")
        for i, record in enumerate(self.frames):
            color = {"freeway": TEAL, "surface": BLUE, None: "#bdc8c9"}[record["green"]]
            left = 30 + 980 * i // len(self.frames)
            right = 30 + 980 * (i + 1) // len(self.frames)
            app.box(left, 130, right - left - 1, 13, color)
            if i == self.index:
                app.box(left, 146, right - left - 1, 5, INK)
        app.text(
            30,
            169,
            "Recorded greens    ·    Teal  freeway    /    Blue  surface    /    Grey  all red",
            13,
            MUTED,
        )
        app.text(1010, 169, "Simulation time   ·   1 tick = 1 s", 13, MUTED, False, "e")

        app.box(30, 188, 980, 95, NAVY)
        driver = cars.get(self.selected)
        if driver:
            link = next(s for s in frame["segments"] if s["road"] == driver["road"])
            green = link["light"] == "green"
            name = "Green remaining" if green else "Next green"
            clock = (
                window_text(frame["min_remaining"], frame["max_remaining"])
                if green
                else window_text(*link["next_green"])
            )
            app.text(
                50,
                211,
                f"DRIVER  #{driver['slot']}    /    {driver['road'].upper()}",
                14,
                MINT,
                True,
            )
            app.text(50, 250, f"{name}    {clock}", 23, PAPER, True)
            app.text(444, 213, driver["outlook"], 19, PAPER, True)
            app.text(
                444,
                249,
                f"Earliest arrival   {driver['eta']:.2f} s      ·      {driver['ahead']} ahead in lane",
                15,
                MINT,
            )
            app.view.create_oval(
                923, 207, 978, 262, fill=MINT if green else "#ff765c", outline=""
            )
            app.text(950, 234, link["light"].upper(), 12, NAVY, True, "center")
        else:
            app.text(
                50,
                234,
                "Driver passed the signal or is off screen. Select Next driver or Reset.",
                17,
                PAPER,
                True,
            )

        for x, h in (
            (44, "Segment"),
            (310, "Mean speed"),
            (486, "Trip time"),
            (602, "Exits"),
            (755, "Phase"),
            (988, "Next green"),
        ):
            app.text(x, 306, h, 13, MUTED, True, "w" if x == 44 else "e")
        for i, segment in enumerate(frame["segments"]):
            y = 332 + 32 * i
            app.box(30, y - 14, 980, 30, "#edf3f1")
            app.text(44, y, segment["road"].title(), 15, INK, True)
            for x, text in (
                (310, value(segment["speed"])),
                (486, value(segment["travel_ticks"])),
                (602, segment["completed"]),
                (755, segment["light"].upper()),
                (
                    988,
                    "Now"
                    if segment["light"] == "green"
                    else window_text(*segment["next_green"]),
                ),
            ):
                app.text(
                    x,
                    y,
                    text,
                    15,
                    TEAL if segment["light"] == "green" else INK,
                    True,
                    "e",
                )
        app.text(
            30,
            398,
            f"Prior 5 ticks through {frame['measured_through']}   ·   Speed in map px/step   ·   Trip time in seconds for recent exits   ·   — no samples",
            13,
            MUTED,
        )

        for i, d in enumerate(frame["detectors"]):
            x = 30 + i * 330
            active = d["detected"] or d["waiting"]
            app.box(x, 421, 320, 60, "#ddf2eb" if active else "#ecefea")
            app.text(x + 12, 438, LANES[d["lane"]], 14, INK, True)
            app.text(
                x + 12,
                463,
                f"{d['waiting']} stopped   ·   Detector "
                + ("occupied" if d["detected"] else "clear"),
                14,
                TEAL if active else MUTED,
            )
        app.text(30, 505, frame["reason"], 15, INK, True)
        app.text(1010, 505, "≥ means no upper bound yet", 13, MUTED, False, "e")
        self.route_test()
        if app.trace.error:
            app.text(1010, 707, "Trace unavailable", 12, RUST, True, "e")

    def route_test(self):
        app = self.app
        probe = app.results["city"]["probe"]
        app.box(30, 530, 980, 167, NAVY)
        if not probe:
            app.text(
                50,
                610,
                "No guided freeway driver received the report in time for the route test.",
                16,
                PAPER,
            )
            return
        pair = probe["trip"]
        app.text(
            48,
            554,
            f"SEPARATE ROUTE TEST   /   DRIVER #{probe['slot']} AT TICK {probe['tick']}",
            14,
            MINT,
            True,
        )
        saved = pair["saved_ticks"]
        effect = (
            "Unfinished pair"
            if saved is None
            else "No change"
            if not saved
            else f"Signal timing {'saved' if saved > 0 else 'added'} {abs(saved):.2f} s"
        )
        app.text(990, 554, effect, 16, PAPER, True, "e")
        for x, h in (
            (48, "At the fork"),
            (260, "Segment ETA"),
            (395, "Light wait"),
            (517, "Local ETA"),
            (650, "Chosen by"),
            (825, "Stopped on red"),
            (984, "Actual trip"),
        ):
            app.text(x, 583, h, 13, MINT, False, "w" if x == 48 else "e")
        for i, road in enumerate(("freeway", "surface")):
            e = probe["estimates"][road]
            y = 609 + 27 * i
            rule = (
                "Both"
                if pair["baseline"]["route"] == pair["candidate"]["route"] == road
                else "Segments"
                if pair["baseline"]["route"] == road
                else "Signal"
                if pair["candidate"]["route"] == road
                else "—"
            )
            actual = next(
                (
                    pair[k]
                    for k in ("baseline", "candidate")
                    if pair[k]["route"] == road
                ),
                None,
            )
            app.text(48, y, road.title(), 14, PAPER, True)
            for x, t in (
                (260, value(e["observed"])),
                (395, value(e["wait"])),
                (517, value(e["total"])),
                (650, rule),
                (825, value(actual["stopped_on_red"] if actual else None)),
                (984, value(actual["elapsed_ticks"] if actual else None)),
            ):
                app.text(x, y, t, 14, PAPER, True, "e")
        app.text(
            48,
            674,
            "Seconds   ·   One local green only. Unknown wait (—) falls back to segment time. Local ETA replaces past stops near the light.",
            13,
            MINT,
        )
