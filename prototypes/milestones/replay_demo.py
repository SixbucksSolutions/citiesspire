"""Compare one and many workers, then inspect individual traffic ticks."""

import tkinter as tk
from abc import ABC, abstractmethod
from concurrent.futures import Future, ThreadPoolExecutor
from typing import Any

from demo_window import Anchor, fit_demo
from motion import STEPS
from playtest_watch import start_for_window
from replay import arguments, paired
from run_trace import RunTrace
from trace_ids import new_session_id
from traffic import RUN_LENGTH

NAVY = "#102732"
INK = "#153942"
PAPER = "#fcfbf6"
MINT = "#84e4c0"
CYAN = "#00ffff"
TEAL = "#007a70"
MUTED = "#506970"
LINE = "#d2dfda"
RUST = "#b84022"


def run_suite(cases, workers, trace):
    """Return compact playback rows. Keep the full evidence in local JSONL."""
    trace.emit(
        "run_start",
        0,
        scenario="worker_replay",
        workers=workers,
        inputs=[
            {"name": c.name, "scenario": c.scenario, "commands": c.commands}
            for c in cases
        ],
    )
    results = []
    try:
        for case in cases:
            timeline = []

            def inspect(a, b, left, right, timeline=timeline):
                timeline.append(
                    (
                        a == b,
                        a["completed"],
                        len(a["waiting"]),
                        a["steps"][-1]["merges"],
                        left / 1e6,
                        right / 1e6,
                    )
                )

            result = paired(case, workers, trace, inspect_tick=inspect)
            results.append((result, timeline))
        summary = {
            "workers": workers,
            "cases": len(results),
            "matched_ticks": sum(r["matched_ticks"] for r, _ in results),
            "total_ticks": RUN_LENGTH * len(results),
            "first_divergence": next(
                (r["difference"]["tick"] for r, _ in results if r["difference"]), None
            ),
            "worst_one_ms": max(r["one"]["worst_ms"] for r, _ in results),
            "worst_many_ms": max(r["many"]["worst_ms"] for r, _ in results),
        }
        trace.finish("complete", RUN_LENGTH, replay=summary)
        return results, summary
    finally:
        if not trace.closed:
            trace.finish("error", 0)


class ExperimentWindow(ABC):
    """Run experiments outside Tk, with one trace reader per window."""

    def __init__(self, root, seed, title, height):
        self.root = root
        self.seed = seed
        self.session = new_session_id()
        self.stop = None
        self.pool = ThreadPoolExecutor(max_workers=1)
        self.future = None
        self.results = []
        self.summary = {}
        self.error = None
        self.height = height
        root.title(f"CitiesSpire  ·  {title}")
        root.resizable(False, False)
        fit_demo(root, 1040, self.height, fixed=True)
        self.view = tk.Canvas(
            root, width=1040, height=self.height, highlightthickness=0, bg=PAPER
        )
        self.view.pack()
        self.view.bind("<Button-1>", self.click)
        root.bind("<space>", lambda _: self.run())
        root.protocol("WM_DELETE_WINDOW", self.close)
        self.run()

    @abstractmethod
    def click(self, event):
        """Implemented by the experiment view."""
        raise NotImplementedError

    @abstractmethod
    def submit(self) -> Future[Any]:
        """Implemented by the experiment view."""
        raise NotImplementedError

    @abstractmethod
    def draw(self):
        """Implemented by the experiment view."""
        raise NotImplementedError

    @abstractmethod
    def accept(self, result):
        """Implemented by the experiment view."""
        raise NotImplementedError

    def close(self):
        self.root.destroy()
        self.pool.shutdown(wait=True)
        if self.stop:
            self.stop.set()

    def run(self):
        if self.future is not None:
            return
        self.results = []
        self.summary = {}
        self.error = None
        self.trace = RunTrace(self.seed, True, session_id=self.session)
        if not self.stop:
            self.stop = start_for_window(self.trace, window=self)
        self.future = self.submit()
        self.draw()
        self.root.after(50, self.poll)

    def poll(self):
        assert self.future is not None
        if not self.future.done():
            self.root.after(50, self.poll)
            return
        try:
            self.accept(self.future.result())
        except (OSError, RuntimeError, ValueError, KeyError, TypeError) as error:
            self.error = f"Experiment stopped ({type(error).__name__}). Check the command-line report."
        self.future = None
        self.draw()

    def box(self, x, y, w, h, color):
        self.view.create_rectangle(x, y, x + w, y + h, fill=color, outline="")

    def text(
        self,
        x,
        y,
        value,
        size=14,
        color=INK,
        bold=False,
        anchor: Anchor = "w",
    ):
        self.view.create_text(
            x,
            y,
            text=value,
            fill=color,
            anchor=anchor,
            font=("Segoe UI", -size, "bold" if bold else "normal"),
        )


class ReplayWindow(ExperimentWindow):
    def __init__(self, root, cases, workers):
        self.cases = cases
        self.workers = workers
        self.selection = (0, 0)
        super().__init__(root, cases[0].seed, "Worker replay", 370 + len(cases) * 79)

    def submit(self):
        return self.pool.submit(run_suite, self.cases, self.workers, self.trace)

    def accept(self, result):
        self.results, self.summary = result
        self.selection = next(
            (
                (i, r["difference"]["tick"] - 1)
                for i, (r, _) in enumerate(self.results)
                if r["difference"]
            ),
            (min(1, len(self.results) - 1), 35),
        )

    def click(self, event):
        if self.future is not None:
            return
        if 16 <= event.y <= 52:
            if 852 <= event.x <= 1008:
                self.run()
            for i, count in enumerate((2, 4, 8, 16)):
                if 603 + i * 55 <= event.x <= 651 + i * 55:
                    self.workers = count
                    self.run()
            return
        row = (event.y - 188) // 79
        if 0 <= row < len(self.results) and 233 <= event.x < 593:
            self.selection = row, (event.x - 233) // 6
            self.draw()

    def draw(self):
        self.view.delete("all")
        self.box(0, 0, 1040, 68, NAVY)
        for i, h in enumerate((17, 34, 24)):
            self.box(30 + 10 * i, 51 - h, 7, h, MINT)
        self.text(73, 33, "CitiesSpire", 23, PAPER, True)
        self.text(232, 34, "Worker replay", 17, MINT)
        self.text(580, 34, "Local threads", 14, PAPER, False, "e")
        for i, n in enumerate((2, 4, 8, 16)):
            x = 603 + 55 * i
            self.box(x, 16, 48, 36, MINT if n == self.workers else "#264650")
            self.text(
                x + 24, 34, n, 15, INK if n == self.workers else PAPER, True, "center"
            )
        self.box(852, 16, 156, 36, TEAL)
        self.text(
            930,
            34,
            "Running…" if self.future else "Run again",
            15,
            PAPER,
            True,
            "center",
        )
        diff = self.summary.get("first_divergence")
        title = self.error or (
            "Comparing traffic…"
            if self.future
            else f"First difference at tick {diff}"
            if diff
            else f"{self.summary['matched_ticks']} of {self.summary['total_ticks']} ticks match"
        )
        self.text(30, 108, title, 24, RUST if diff or self.error else TEAL, True)
        self.text(
            1007,
            108,
            f"Seed {self.cases[0].seed}   /   1 vs {self.workers} workers",
            16,
            INK,
            True,
            "e",
        )
        self.text(
            30,
            141,
            f"Each tick checks all {STEPS} movement steps, merge decisions and events. Select a tick to inspect it.",
            14,
            MUTED,
        )
        for x, t in (
            (30, "SCENARIO"),
            (233, "TICKS   1 – 60"),
            (617, "MATCHED"),
            (749, "WORST   /   1"),
            (885, f"WORST   /   {self.workers}"),
        ):
            self.text(x, 173, t, 12, MUTED, True)
        for i, case in enumerate(self.cases):
            y = 188 + i * 79
            selected = i == self.selection[0] and bool(self.results)
            self.box(20, y, 1000, 74, "#e4f3ee" if selected else "#eff3ef")
            self.text(30, y + 22, case.name, 16, INK, True)
            choice = self.results[i][0]["choice"] if self.results else None
            route = "Both routes" if case.scenario == "last_exit" else "Freeway"
            if choice and choice["route"]:
                route = (
                    f"{choice['route'].capitalize()}   ·   Arrived {choice['arrival']}"
                )
            self.text(
                30,
                y + 49,
                route,
                13,
                MUTED,
            )
            if not self.results:
                continue
            r, ticks = self.results[i]
            for j, (ok, *_) in enumerate(ticks):
                self.box(233 + j * 6, y + 20, 5, 32, TEAL if ok else RUST)
                if selected and self.selection[1] == j:
                    self.box(232 + j * 6, y + 55, 7, 5, NAVY)
            self.text(
                617,
                y + 35,
                f"{r['matched_ticks']} / {RUN_LENGTH}",
                17,
                TEAL if not r["difference"] else RUST,
                True,
            )
            for x, k in ((749, "one"), (885, "many")):
                self.text(x, y + 23, f"{r[k]['worst_ms']:.2f} ms", 16, INK, True)
                self.text(x, y + 48, f"Tick {r[k]['worst_tick']}", 13, MUTED)
        if self.results:
            self.detail()
        if self.trace.error:
            self.text(1007, 140, "Trace unavailable", 13, RUST, True, "e")

    def detail(self):
        i, j = self.selection
        result, ticks = self.results[i]
        _, completed, waiting, merges, one, many = ticks[j]
        y = self.height - 170
        self.box(20, y, 1000, 116, NAVY)
        self.text(
            36, y + 24, f"{result['case']['name']}   /   Tick {j + 1}", 17, MINT, True
        )
        self.text(
            997, y + 24, f"{one:.2f} ms   /   {many:.2f} ms", 15, PAPER, True, "e"
        )
        d = result["difference"]
        if d:
            where = f"Tick {d['tick']}"
            if "first_different_substep" in d:
                where += f"   ·   Step {d['first_different_substep']}"
            self.text(
                36,
                y + 57,
                f"First difference   ·   {where}   ·   {d['field']}"[:122],
                14,
                "#ffbe88",
            )
            self.text(
                36,
                y + 88,
                f"1 worker   {str(d['one'])[:46]}     /     {self.workers} workers   {str(d['many'])[:46]}",
                14,
                PAPER,
            )
        else:
            self.text(
                36,
                y + 57,
                f"{completed} reached the bridge    ·    {waiting} unfinished    ·    {merges} merges    ·    All {result['many']['workers_used']} workers ran jobs",
                15,
                PAPER,
            )
            cmds = "   /   ".join(
                f"{t}  {c.replace('_', ' ')}" for t, c in result["case"]["commands"]
            )
            self.text(
                36,
                y + 88,
                "After tick   " + (cmds if len(cmds) <= 115 else cmds[:112] + "…"),
                13,
                "#c4dcd8",
            )
        self.text(
            30,
            self.height - 27,
            "Timing includes simulation and worker coordination. Drawing, record comparison and logging are excluded.",
            13,
            MUTED,
        )


if __name__ == "__main__":
    inputs, size = arguments(__doc__)
    window = tk.Tk()
    ReplayWindow(window, inputs, size)
    window.mainloop()
