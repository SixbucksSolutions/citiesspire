"""Inspect the effect of replacing one driver's detour acceptance rule."""

import tkinter as tk
from tkinter import ttk

from example_policy import SurfaceLimit
from policy_study import arguments, study
from replay_demo import (
    INK,
    MINT,
    MUTED,
    NAVY,
    PAPER,
    RUST,
    TEAL,
    ExperimentWindow,
)

GROUPS = {
    "changed": "Changed route",
    "freeway": "Stayed on freeway",
    "surface": "Stayed on surface road",
    "total": "All completed pairs",
}
PALE = "#e8f4ef"


def elapsed(trip):
    value = trip["elapsed_ticks"]
    return "Unfinished" if value is None else f"{value:.2f}"


def show_trips(root, report, group, *, labels=("Stock", "New"), decisions=None):
    """Display recorded per-driver effects without starting another simulation."""
    dialog = tk.Toplevel(root)
    title = "Unfinished pairs" if group == "unfinished" else GROUPS[group]
    dialog.title(f"CitiesSpire  ·  {title}  ·  Time in ticks")
    columns = {
        "Trip": 70,
        "Type": 78,
        **({"Guidance": 115} if decisions is not None else {}),
        f"{labels[0]} route": 125,
        f"{labels[1]} route": 125,
        f"{labels[0]} time": 110,
        f"{labels[1]} time": 110,
        "Saved": 90,
    }
    grid = ttk.Treeview(dialog, columns=tuple(columns), show="headings", height=15)
    for col, width in columns.items():
        grid.column(col, width=width, anchor="center")
        grid.heading(col, text=col)
    rows = []
    for outcome in report["outcomes"]:
        delta = outcome["saved_ticks"]
        if delta is None:
            if group != "unfinished":
                continue
        elif group not in ("total", outcome["group"]):
            continue
        rows.append(outcome)
    rows.sort(key=lambda t: (-abs(t["saved_ticks"] or 0), t["identity"]["slot"]))
    for t in rows:
        a, b = t["baseline"], t["candidate"]
        diff = t["saved_ticks"]
        guidance = ()
        if decisions is not None:
            d = decisions[t["id"]]
            guidance = (
                "Warned" if d["warned"] else "Guided" if d["guided"] else "None",
            )
        grid.insert(
            "",
            "end",
            values=(
                f"#{t['identity']['slot']}",
                t["identity"]["kind"].title(),
                *guidance,
                a["route"] or "—",
                b["route"] or "—",
                elapsed(a),
                elapsed(b),
                "Excluded" if diff is None else f"{diff:+.2f}",
            ),
        )
    bar = ttk.Scrollbar(dialog, orient="vertical", command=grid.yview)
    grid.configure(yscrollcommand=bar.set)
    bar.pack(side="right", fill="y")
    grid.pack(fill="both", expand=True)
    tag = getattr(root, "playtest_tag", None)
    if tag:
        tag(grid)
        tag(bar)
    dialog.bind("<Escape>", lambda _: dialog.destroy())


def draw_groups(app, report, top):
    headers = (
        (332, "Pairs"),
        (438, "Faster"),
        (535, "Slower"),
        (641, "Same"),
        (751, "Ticks saved"),
        (865, "Ticks lost"),
        (979, "Net saved"),
    )
    for x, title in headers:
        app.text(x, top - 16, title, 13, MUTED, False, "e")
    for i, (key, name) in enumerate(GROUPS.items()):
        row = report["groups"][key]
        y = top + i * 40
        app.box(
            30,
            y,
            980,
            38,
            PALE if key == "total" else "#f0f2ed" if i % 2 == 0 else PAPER,
        )
        app.text(43, y + 19, name + "   ›", 15, INK, True)
        for (x, _), field in zip(
            headers,
            (
                "paired_completed",
                "gainers",
                "losers",
                "unchanged",
                "ticks_gained",
                "ticks_lost",
                "net_saved",
            ),
            strict=True,
        ):
            n = row[field]
            value = (
                f"{n:+.2f}"
                if field == "net_saved"
                else f"{n:.2f}"
                if field.startswith("ticks")
                else str(n)
            )
            color = RUST if n < 0 or (field in ("losers", "ticks_lost") and n) else INK
            app.text(x, y + 19, value, 15, color, key == "total", "e")
    app.text(
        43,
        top + 180,
        f"{len(report['unfinished'])} unfinished pairs excluded from savings    ›",
        14,
        TEAL,
        True,
    )


class PolicyWindow(ExperimentWindow):
    def __init__(self, root, seed=42, workers=4, limit=0):
        self.workers = workers
        self.limit = limit
        super().__init__(root, seed, "Detour policies", 704)

    def submit(self):
        return self.pool.submit(
            study,
            self.seed,
            SurfaceLimit(self.limit),
            workers=self.workers,
            trace=self.trace,
        )

    def accept(self, result):
        self.results = result
        self.summary = result["summary"]
        if not result["report"]:
            failure = result["stock"]["difference"] or result["candidate"]["difference"]
            self.error = (
                f"Replay differed at tick {failure['tick']}. Trip comparison withheld."
            )

    def click(self, event):
        if self.future is not None:
            return
        x, y = event.x, event.y
        if 16 <= y <= 52:
            if 600 <= x <= 716 or 724 <= x <= 840:
                self.limit = int(x >= 724)
                self.run()
            elif 854 <= x <= 1010:
                self.run()
        elif self.results and not self.error and 28 <= x <= 1012:
            if 343 <= y < 503:
                show_trips(
                    self.root, self.results["report"], tuple(GROUPS)[(y - 343) // 40]
                )
            elif 507 <= y < 544:
                show_trips(self.root, self.results["report"], "unfinished")

    def draw(self):
        self.view.delete("all")
        self.box(0, 0, 1040, 68, NAVY)
        for i, h in enumerate((17, 34, 24)):
            self.box(30 + 10 * i, 51 - h, 7, h, MINT)
        self.text(73, 33, "CitiesSpire", 23, PAPER, True)
        self.text(231, 34, "Detour policies", 17, MINT)
        self.text(586, 34, "Surface limit", 14, PAPER, False, "e")
        for i, title in enumerate(("Empty only", "Allow one")):
            x = 600 + i * 124
            self.box(x, 16, 116, 36, MINT if self.limit == i else "#264650")
            self.text(
                x + 58, 34, title, 14, INK if self.limit == i else PAPER, True, "center"
            )
        self.box(854, 16, 156, 36, TEAL)
        self.text(
            932,
            34,
            "Running…" if self.future else "Run again",
            15,
            PAPER,
            True,
            "center",
        )
        if self.future or self.error:
            self.text(
                30,
                113,
                self.error or "Replaying both policies…",
                19,
                RUST if self.error else TEAL,
                True,
            )
            return
        report = self.results["report"]
        net = report["groups"]["total"]["net_saved"]
        headline = (
            f"Replacement saved {net:.2f} travel ticks"
            if net > 0
            else f"Replacement added {-net:.2f} travel ticks"
            if net < 0
            else "No change in total travel time"
        )
        self.text(30, 105, headline, 24, TEAL if net >= 0 else RUST, True)
        known = self.results["stock"]["choice"]["observation"]
        self.text(
            1010,
            106,
            f"Seed {self.seed}    /    {len(report['outcomes'])} trips    /    {self.summary['matched_ticks']} ticks verified",
            14,
            INK,
            True,
            "e",
        )
        self.text(
            30,
            139,
            f"Driver #{known['slot']} received the warning at tick {known['report_tick']}. At the fork on tick {known['tick']}, {known['surface_count']} on the surface road and {known['freeway_count']} on the freeway.",
            15,
            MUTED,
        )
        selected = next(t for t in report["outcomes"] if t["id"] == known["vehicle_id"])
        for x, label, key, side, color in (
            (30, "STOCK", "stock", "baseline", TEAL),
            (528, "REPLACEMENT", "candidate", "candidate", "#245a93"),
        ):
            decision = self.results[key]["choice"]
            self.box(x, 165, 482, 108, "#edf3f1")
            self.box(x, 165, 5, 108, color)
            self.text(x + 20, 186, label, 12, color, True)
            self.text(x + 20, 217, decision["route"].title(), 22, INK, True)
            self.text(
                x + 463, 217, elapsed(selected[side]) + " ticks", 17, color, True, "e"
            )
            self.text(x + 20, 252, decision["reason"].capitalize(), 14, MUTED)
        self.text(30, 302, "Who gained or lost time?", 18, INK, True)
        self.text(1010, 302, "Select a row for individual trips", 13, TEAL, True, "e")
        draw_groups(self, report, 343)
        self.box(30, 551, 980, 103, NAVY)
        self.text(
            46, 574, "ROAD QUEUES     /     STOCK  →  REPLACEMENT", 12, MINT, True
        )
        for i, (road, title) in enumerate(
            (("surface", "Surface road"), ("freeway", "Freeway"))
        ):
            a = self.results["stock"]["queues"][road]
            b = self.results["candidate"]["queues"][road]
            y = 604 + 27 * i
            self.text(46, y, title, 15, PAPER, True)
            self.text(315, y, f"Peak stopped    {a['peak']}  →  {b['peak']}", 15, PAPER)
            self.text(
                622,
                y,
                f"Wait    {a['wait']:.2f}  →  {b['wait']:.2f} vehicle-ticks",
                15,
                PAPER,
            )
        self.text(
            30,
            678,
            f"Positive savings favor the replacement. Each rule was replayed with 1 and {self.workers} workers.",
            13,
            MUTED,
        )
        if self.trace.error:
            self.text(1010, 678, "Trace unavailable", 13, RUST, True, "e")


if __name__ == "__main__":
    args = arguments(__doc__)
    root = tk.Tk()
    PolicyWindow(root, args.seed, args.workers, args.limit)
    root.mainloop()
