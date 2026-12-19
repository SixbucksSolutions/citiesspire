"""Rule lab: compare a JavaScript detour rule, observe a fork and test delivery."""

import argparse
import tkinter as tk
from concurrent.futures import ThreadPoolExecutor
from threading import Event

from binding_study import MODES, PROOFS, experiment
from binding_wire import WireError
from demo_window import Anchor, fit_demo
from playtest_watch import start_for_window
from replay_demo import INK, LINE, MINT, MUTED, NAVY, PAPER, RUST, TEAL
from run_trace import RunTrace
from trace_ids import new_session_id
from traffic import RUN_LENGTH
from warning import EARLY_TICK, FORK_TICK, WarningFlow

W, H = 1320, 866
SOFT = "#e0ece6"
WASH = "#eff3ed"
SLATE = "#264855"
GOLD = "#ffc860"
BLUE = "#3267a1"
LABELS = {"compare": "Compare rules", "faults": "Test replies", "batch": "Batch costs"}
FAULTS = {
    "reversed": ("Reverse order", "Reassemble the batch by ID"),
    "identical_duplicate": ("Duplicate", "Count the same choice only once"),
    "delayed": ("Delayed reply", "Accept the same decision after a wait"),
    "conflict": ("Conflicting duplicate", "Two choices claim the same ID"),
    "missing": ("Missing reply", "An expected driver has no choice"),
    "stale_generation": ("After restart", "Old reply, same batch number"),
    "unknown": ("Unknown driver", "An extra ID was never requested"),
    "bad_envelope": ("Wrong version", "The schema version changed"),
}


class RuleWindow:
    def __init__(self, root, seed=42, *, directory=None):
        self.root = root
        self.seed = seed
        self.directory = directory
        root.title("CitiesSpire  ·  Rule lab")
        self.scale = fit_demo(root, W, H)
        root.resizable(False, False)
        self.view = tk.Canvas(
            root, width=self.px(W), height=self.px(H), bg=PAPER, highlightthickness=0
        )
        self.view.pack(expand=True)
        self.mode = "compare"
        self.result: dict | None = None
        self.error = None
        self.busy = None
        self.timer = None
        self.session = new_session_id()
        self.stop = Event()
        self.pool = ThreadPoolExecutor(max_workers=1)
        # Give the reader a session before the first experiment, even when idle.
        ready = RunTrace(seed, True, directory, session_id=self.session)
        ready.emit("run_start", 0, scenario="rule_lab_setup")
        ready.finish("ready", 0)
        self.trace = ready
        self.reader = start_for_window(ready, window=self)
        self.view.bind("<Button-1>", self.click)
        self.view.bind("<Motion>", self.hover)
        for i, mode in enumerate(MODES, 1):
            root.bind(str(i), lambda _, m=mode: self.start(m))
        root.bind("<space>", lambda _: self.start(self.mode))
        root.protocol("WM_DELETE_WINDOW", self.close)
        self.draw()

    def close(self):
        self.stop.set()
        if self.timer is not None:
            self.root.after_cancel(self.timer)
        self.reader.set()
        self.root.destroy()
        self.pool.shutdown(wait=False)

    def px(self, n):
        return round(n * self.scale)

    def box(self, x, y, w, h, color):
        self.view.create_rectangle(
            self.px(x),
            self.px(y),
            self.px(x + w),
            self.px(y + h),
            fill=color,
            outline="",
        )

    def text(
        self,
        x,
        y,
        value,
        size=15,
        color=INK,
        bold=False,
        anchor: Anchor = "w",
    ):
        self.view.create_text(
            self.px(x),
            self.px(y),
            text=value,
            anchor=anchor,
            fill=color,
            font=(
                "Segoe UI",
                -self.px(size),
                "bold" if bold else "normal",
            ),
        )

    def line(self, points, color, width, **kwargs):
        self.view.create_line(
            *(self.px(v) for v in points),
            fill=color,
            width=max(1, self.px(width)),
            **kwargs,
        )

    def button(self, x, y, w, label, mode, active=False, dark=False):
        selected = (MINT, NAVY) if dark else (TEAL, PAPER)
        bg, fg = selected if active else (SLATE, PAPER) if dark else (SOFT, INK)
        self.box(x, y, w, 39, bg)
        self.text(x + w / 2, y + 19, label, 15, fg, True, "center")
        if self.busy is None:
            self.buttons.append((x, y, x + w, y + 39, mode))

    def target(self, event):
        x, y = event.x / self.scale, event.y / self.scale
        return next(
            (m for a, b, c, d, m in self.buttons if a <= x < c and b <= y < d), None
        )

    def click(self, event):
        target = self.target(event)
        if target:
            self.start(target)

    def hover(self, event):
        self.view.configure(cursor="hand2" if self.target(event) else "")

    def start(self, mode):
        if self.busy is not None:
            return
        self.mode = mode
        self.error = self.result = None
        trace = RunTrace(self.seed, True, self.directory, session_id=self.session)
        self.trace = trace
        self.busy = self.pool.submit(experiment, mode, self.seed, trace, stop=self.stop)
        self.view.configure(cursor="watch")
        self.draw()
        self.poll()

    def poll(self):
        self.timer = None
        assert self.busy is not None
        if not self.busy.done():
            self.timer = self.root.after(55, self.poll)
            return
        try:
            self.result = self.busy.result()
        except WireError as exc:
            self.error = f"{exc.code} · {exc}"
        except (OSError, RuntimeError, ValueError) as exc:
            self.error = f"Check stopped · {type(exc).__name__}"
        finally:
            self.busy = None
            self.view.configure(cursor="")
            self.draw()

    def draw(self):
        self.buttons = []
        self.view.delete("all")
        self.box(0, 0, W, 70, NAVY)
        for i, h in enumerate((17, 33, 24)):
            self.box(23 + i * 10, 51 - h, 7, h, MINT)
        self.text(66, 34, "CitiesSpire", 23, PAPER, True)
        self.text(231, 34, "Rule lab", 19, MINT)
        self.text(448, 34, f"Seed {self.seed}", 15, PAPER, True, "e")
        for i, mode in enumerate(MODES):
            self.button(
                559 + i * 248,
                15,
                236,
                f"{i + 1}     {LABELS[mode]}",
                mode,
                self.mode == mode,
                True,
            )
        self.box(858, 70, 462, H - 70, WASH)
        self.box(858, 70, 1, H - 70, LINE)
        if self.error or self.busy is not None:
            self.text(
                37,
                135,
                "Experiment stopped"
                if self.error
                else "Running " + LABELS[self.mode].lower() + "…",
                28,
                INK,
                True,
            )
            self.text(
                37,
                191,
                (self.error or "Waiting for verified results from the local adapter.")[
                    :85
                ],
                16,
                RUST if self.error else MUTED,
            )
            self.text(37, 238, "No fallback rule is selected on failure.", 16, MUTED)
            self.text(888, 130, "Local pipe adapter", 21, INK, True)
            self.text(888, 179, "Trusted JavaScript process  ·  Node.js", 16, TEAL)
            self.text(888, 218, "If unavailable, check Node.js on PATH.", 15, MUTED)
            self.text(888, 251, "Press Space to retry a stopped experiment.", 15, MUTED)
            return
        if self.mode == "compare":
            self.comparison()
        elif self.mode == "faults":
            self.faults()
        else:
            self.batches()

    def fork(self):
        data = self.result
        self.box(26, 190, 804, 237, "#e6eee5")
        self.box(296, 210, 276, 196, "#dae7de")
        upper = (170, 314, 224, 314, 305, 257, 545, 257, 636, 314, 685, 314)
        lower = (170, 314, 224, 314, 305, 368, 545, 368, 636, 314, 685, 314)
        for path in (upper, lower):
            self.line(path, SLATE, 29, smooth=True, splinesteps=18)
        self.line((71, 314, 213, 314), SLATE, 29)
        self.line((660, 314, 772, 314), SLATE, 29)
        for points in (upper, lower):
            self.line(points, "#d1e1d8", 1, dash=(self.px(7), self.px(7)), smooth=True)
        if data:
            for key, color in (("stock", MINT), ("changed", GOLD)):
                points = upper if data[key]["route"] == "surface" else lower
                self.line(points[2:-2], color, 4, smooth=True, arrow="last")
        for x in (407, 424, 441):
            self.line((x, 375, x + 8, 366), RUST, 5)
        self.text(425, 223, "Surface street", 16, TEAL, True, "center")
        self.text(425, 401, "Freeway   ·   lane blocked", 15, INK, True, "center")
        self.box(85, 308, 25, 12, GOLD)
        self.text(
            101, 277, f"Driver #{WarningFlow.target_slot}", 15, INK, True, "center"
        )
        self.text(187, 357, f"Fork  ·  {FORK_TICK}", 14, MUTED, True, "center")
        self.text(724, 279, "Bridge entry", 15, INK, True, "center")
        self.text(425, 302, "Decision point", 13, MUTED, False, "center")
        self.text(425, 328, "US-101   →   Bay Bridge", 17, INK, True, "center")

    def comparison(self):
        data = self.result
        self.text(28, 112, "One fork, two rule implementations", 27, INK, True)
        self.text(
            29,
            154,
            f"Blockage reported at tick {EARLY_TICK}. The driver chooses at tick {FORK_TICK}.",
            17,
            MUTED,
        )
        self.fork()
        self.text(28, 463, "Replay checks", 21, INK, True)
        self.text(
            830, 463, "Exact committed JSON   ·   60 turns each", 15, MUTED, False, "e"
        )
        self.box(28, 490, 802, 34, NAVY)
        self.text(42, 507, "Experiment", 14, PAPER, True)
        self.text(445, 507, "Reference", 14, PAPER, True)
        self.text(814, 507, "Matched", 14, PAPER, True, "e")
        refs = (
            "Python stock",
            "Python stock",
            "Python limit of zero",
            "First JavaScript limit run",
            "Uninterrupted limit run",
        )
        for i, ((key, label), ref) in enumerate(zip(PROOFS.items(), refs, strict=True)):
            y = 528 + 46 * i
            self.box(28, y, 802, 42, WASH if i % 2 == 0 else "#f6f6ee")
            self.text(42, y + 21, label, 16, INK, True)
            self.text(445, y + 21, ref, 15, MUTED)
            value = f"{data['matches'][key]} / {RUN_LENGTH}" if data else "Pending"
            self.text(814, y + 21, value, 16, TEAL if data else MUTED, True, "e")
        self.box(28, 769, 802, 62, SOFT)
        self.text(
            42,
            800,
            "Turn records matched" if data else "Ready to run on this PC",
            18,
            INK,
            True,
        )
        if data:
            self.text(
                811,
                800,
                f"{data['summary']['matched']} / {data['summary']['total']}",
                24,
                TEAL,
                True,
                "e",
            )
        else:
            self.button(606, 780, 206, "Compare rules", "compare", True)
        self.text(887, 115, "What the driver knows", 21, INK, True)
        self.text(887, 151, "One observation goes to both rules.", 15, MUTED)
        for i, (name, field) in enumerate(
            (
                ("Surface vehicles", "surface_count"),
                ("Freeway vehicles", "freeway_count"),
            )
        ):
            x = 888 + 202 * i
            self.text(
                x, 204, str(data["input"][field]) if data else "—", 28, TEAL, True
            )
            self.text(x, 236, name, 14, MUTED)
        self.box(887, 266, 402, 1, LINE)
        self.text(887, 296, "Stock rule   ·   Python + JavaScript", 17, INK, True)
        self.text(887, 326, "Divert for a timely closure report.", 15, MUTED)
        self.text(
            887,
            363,
            ("→  " + data["stock"]["route"].title()) if data else "Awaiting decision",
            18,
            TEAL,
            True,
        )
        self.text(887, 404, "Modified rule   ·   Limit of zero", 17, INK, True)
        self.text(887, 435, "Divert only to an empty surface street.", 15, MUTED)
        self.text(
            887,
            472,
            ("→  " + data["changed"]["route"].title()) if data else "Awaiting decision",
            18,
            RUST,
            True,
        )
        self.box(859, 508, 461, 358, NAVY)
        if not data:
            self.text(888, 549, "Try a different rule", 21, MINT, True)
            for i, line in enumerate(
                (
                    "Click Compare rules in the top bar.",
                    "A local JavaScript process observes a choice,",
                    "then makes the same choice itself.",
                    "",
                    "Next, change one rule and see which trips",
                    "gain or lose time. Replay from tick 29 to",
                    "check that a restart gives the same result.",
                )
            ):
                self.text(888, 600 + i * 30, line, 16, PAPER)
            return
        summary = data["summary"]
        self.text(888, 545, "What changed?", 21, MINT, True)
        self.text(
            888,
            585,
            f"Observer saw {summary['observer']}. First difference at tick {summary['first_change']}.",
            15,
            PAPER,
        )
        probe = data["probe"]
        a, b = probe["baseline"]["elapsed_ticks"], probe["candidate"]["elapsed_ticks"]
        self.text(
            888,
            620,
            f"Driver #{data['input']['slot']}    {a:.2f} → {b:.2f} ticks"
            if a is not None and b is not None
            else "Tracked trip unfinished",
            17,
            GOLD,
            True,
        )
        self.text(
            888,
            663,
            f"{summary['completed']} paired trips    ·    {summary['unfinished']} unfinished",
            16,
            PAPER,
        )
        self.text(
            888,
            695,
            f"{summary['gainers']} faster    ·    {summary['losers']} slower",
            16,
            PAPER,
        )
        self.text(
            888,
            728,
            f"{summary['ticks_gained']:.2f} ticks saved    ·    {summary['ticks_lost']:.2f} ticks lost",
            15,
            PAPER,
        )
        self.button(888, 783, 192, "Test replies   →", "faults", True, True)

    def faults(self):
        assert self.result is not None
        rows = self.result["rows"]
        summary = self.result["summary"]
        success = summary["cases"] == summary["passed"]
        self.text(28, 112, "What happens to a bad reply?", 27, INK, True)
        self.text(
            29,
            154,
            "Each test uses 16 decisions. The host checks the whole batch before releasing it.",
            16,
            MUTED,
        )
        self.box(28, 192, 802, 37, NAVY)
        for x, label in (
            (44, "Delivery"),
            (310, "Expected"),
            (517, "Observed"),
            (730, "Check"),
        ):
            self.text(x, 210, label, 15, PAPER, True)
        for i, row in enumerate(rows):
            y = 233 + 64 * i
            self.box(28, y, 802, 60, WASH if i % 2 == 0 else "#f6f6ee")
            self.text(44, y + 29, FAULTS[row["case"]][0], 16, INK, True)
            for x, k in ((310, "expected"), (517, "actual")):
                code = row[k]
                self.text(
                    x,
                    y + 29,
                    "In order" if code == "matched" else "Reject · " + code,
                    16,
                    INK,
                )
            self.text(
                730,
                y + 29,
                "Pass" if row["passed"] else "Fail",
                16,
                TEAL if row["passed"] else RUST,
                True,
            )
        self.text(
            29,
            796,
            "A rejected batch passes its test only if the reason matches.",
            16,
            MUTED,
        )
        self.text(887, 119, "Delivery checks", 21, INK, True)
        self.text(
            887,
            183,
            f"{summary['passed']} / {summary['cases']}",
            38,
            TEAL if success else RUST,
            True,
        )
        self.text(887, 228, "Matched the expected behavior", 16, MUTED)
        self.box(887, 265, 405, 1, LINE)
        sections = (
            (
                "Order by request",
                "The JavaScript rule replies in reverse order.",
                "Driver IDs restore the original sequence.",
            ),
            (
                "Reject stale decisions",
                "Restart, then deliver a previous reply with",
                "the same batch number. Its run ID is stale.",
            ),
            (
                "No silent fallback",
                "A missing or conflicting answer stops that",
                "batch. Waiting longer cannot pick a route.",
            ),
        )
        for i, (title, first, second) in enumerate(sections):
            y = 312 + i * 123
            self.text(887, y, title, 18, INK, True)
            self.text(887, y + 33, first, 15, MUTED)
            self.text(887, y + 57, second, 15, MUTED)
        self.box(859, 692, 461, 174, NAVY)
        self.text(888, 733, "Does it scale?", 20, PAPER, True)
        self.button(888, 779, 192, "Batch costs   →", "batch", True, True)

    def batches(self):
        assert self.result is not None
        rows = self.result["rows"]
        self.text(28, 112, "Cost per decision", 27, INK, True)
        self.text(
            29,
            155,
            "JavaScript via local pipes   ·   One process launch per batch   ·   Lower is better",
            16,
            MUTED,
        )
        # Use the measured value, including the fixed process cost.
        peak = max(r["us_each"] for r in rows)
        for i, row in enumerate(rows):
            y = 215 + 64 * i
            self.text(30, y, f"{row['size']:,}", 17, INK, True)
            self.box(114, y - 11, 514, 22, SOFT)
            self.box(
                114, y - 11, max(1, 514 * row["us_each"] / max(peak, 1e-9)), 22, TEAL
            )
            self.text(819, y, f"{row['us_each']:,.2f} µs", 17, INK, True, "e")
        self.text(28, 490, "Median time for the whole batch", 21, INK, True)
        self.box(28, 526, 802, 36, NAVY)
        for x, label in (
            (184, "Decisions"),
            (375, "Python inline"),
            (592, "JS with pipes"),
            (805, "Verified"),
        ):
            self.text(x, 543, label, 14, PAPER, True, "e")
        for i, row in enumerate(rows):
            y = 566 + 51 * i
            self.box(28, y, 802, 48, WASH if i % 2 == 0 else "#f6f6ee")
            for x, v in (
                (184, f"{row['size']:,}"),
                (375, f"{row['python_ms']:.4f} ms"),
                (592, f"{row['node_ms']:.2f} ms"),
                (805, "All decisions" if row["matched"] else "Mismatch"),
            ):
                self.text(x, y + 24, v, 16, TEAL if x == 805 else INK, True, "e")
        self.text(
            28,
            810,
            "Synthetic observations   ·   No simulated clock time is measured here.",
            15,
            MUTED,
        )
        self.text(888, 119, "What the timer includes", 21, INK, True)
        rows_text = (
            (
                "Python",
                "A direct loop over the stock rule.",
                "No serialization or process startup.",
            ),
            (
                "JavaScript",
                "Construct and validate the request, start",
                "Node, exchange JSON and check the reply.",
            ),
            (
                "Same decisions",
                f"Median of {rows[0]['repeats']} runs per size. Each result",
                "is checked against the Python reference.",
            ),
            (
                "Interpretation",
                "This measures the full adapter cost.",
                "It cannot rank the two languages.",
            ),
        )
        for i, (title, first, second) in enumerate(rows_text):
            y = 198 + 126 * i
            self.text(888, y, title, 18, TEAL, True)
            self.text(888, y + 33, first, 15, MUTED)
            self.text(888, y + 59, second, 15, MUTED)
        self.box(859, 692, 461, 174, NAVY)
        self.text(888, 733, "All three experiments are available above.", 15, PAPER)
        self.button(888, 779, 192, "Measure again", "batch", True, True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--minimized", action="store_true")
    args = parser.parse_args()
    root = tk.Tk()
    if args.minimized:
        root.iconify()
    RuleWindow(root, args.seed)
    root.mainloop()


if __name__ == "__main__":
    main()
