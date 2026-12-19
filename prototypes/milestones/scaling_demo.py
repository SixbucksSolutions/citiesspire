"""Inspect local CPU scaling and replay evidence without running the renderer in the benchmark."""

import argparse
import json
import queue
import threading
import tkinter as tk
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from demo_window import Anchor, fit_demo
from playtest_watch import start_for_window
from replay_demo import INK, LINE, MINT, MUTED, NAVY, PAPER, RUST, TEAL
from run_trace import RunTrace
from scaling_corridor import TICKS
from scaling_study import FORMAT, SECOND, TARGETS, sweep
from scaling_workers import COUNTERS
from trace_ids import new_session_id

W, H = 1260, 800
SLATE = "#244451"
GOLD = "#ffbe52"
ORANGE = "#d18127"
BLUE = "#4174aa"
GREEN = "#e0f2e9"
LIGHT = "#f0f2eb"


def fastest(report, load):
    return min(
        (r for r in report["rows"] if r["pairs"] == load),
        key=lambda r: (bool(r["first_difference"]), r["p95_ms"]),
    )


def checkpoint(report):
    trials = [r for r in report["rows"] if r["workers"] > 1] + report["paced"]
    row = fastest(report, report["loads"][-1])
    summary = {
        k: row[k]
        for k in (
            "pairs",
            "workers",
            "peak_active",
            "requested",
            "completed",
            "successful",
            "transfers",
            "median_ms",
            "p95_ms",
            "ticks_per_second",
        )
    }
    summary.update(
        matched=sum(r["matched"] for r in trials),
        compared=sum(r["ticks"] for r in trials),
    )
    if report["identical"]:
        summary["missed_4x"] = row["targets"]["4"]["overruns"]
        for r in report["paced"]:
            summary[f"paced_{r['paced_target']}x"] = r["achieved"]
    else:
        summary["first_divergence"] = next(
            r["first_difference"]["tick"] for r in trials if r["first_difference"]
        )
    return summary


def measure(trace, seed, loads, workers, ticks, pace, progress, cancel):
    """Keep timings in diagnostic output and only traffic counts in the turn stream."""
    trace.emit(
        "run_start",
        0,
        scenario="local_scaling",
        loads=loads,
        workers=workers,
        duration=ticks,
    )
    current = 0

    def capture(load, _line, sample):
        nonlocal current
        current = sample["tick"]
        trace.emit(
            "scaling_tick",
            current,
            case=load,
            reference={k: sample[k] for k in COUNTERS},
        )

    try:
        report = sweep(
            seed,
            loads=loads,
            workers=workers,
            ticks=ticks,
            pace=pace,
            capture=capture,
            progress=progress,
            cancel=cancel,
        )
        for row in report["rows"]:
            trace.emit("scaling_trial", ticks, trial=row)
        trace.finish(
            "complete",
            ticks,
            scaling=checkpoint(report),
            hardware=report["hardware"],
            paced=report["paced"],
        )
        return report
    finally:
        if not trace.closed:
            trace.finish("cancelled" if cancel.is_set() else "error", current)


class ScalingLab:
    def __init__(self, root, report=None, *, seed=42):
        self.root = root
        root.title("CitiesSpire  ·  Local scaling")
        root.resizable(False, False)
        self.scale = fit_demo(root, W, H, margin=(34, 92))
        self.view = tk.Canvas(
            root, width=self.px(W), height=self.px(H), bg=PAPER, highlightthickness=0
        )
        self.view.pack(expand=True)
        self.seed = seed if not report else report["seed"]
        self.session = new_session_id()
        self.stop = None
        self.pool = ThreadPoolExecutor(max_workers=1)
        self.progress = queue.SimpleQueue()
        self.future = None
        self.timer = None
        self.cancel = threading.Event()
        self.report = None
        self.issue = None
        self.target = 4
        self.buttons = []
        self.view.bind("<Button-1>", self.click)
        root.bind("<Left>", lambda _: self.arrow(-1))
        root.bind("<Right>", lambda _: self.arrow(1))
        root.protocol("WM_DELETE_WINDOW", self.close)
        if report:
            # Inspecting historical evidence is not a fresh playtest. Only a
            # new measurement publishes a run_end completion to the watcher.
            self.trace = RunTrace(self.seed, True, session_id=self.session)
            self.stop = start_for_window(self.trace, window=self)
            self.trace.emit("run_start", 0, scenario="scaling_report", source="saved")
            self.trace.emit(
                "scaling_report", report["ticks"], scaling=checkpoint(report)
            )
            self.accept(report)
        else:
            self.launch(False)

    def px(self, n):
        return round(n * self.scale)

    def close(self):
        self.cancel.set()
        if self.timer:
            self.root.after_cancel(self.timer)
        self.pool.shutdown(wait=True)
        if not self.trace.closed:
            self.trace.finish("window_close", 0)
        if self.stop:
            self.stop.set()
        self.root.destroy()

    def box(self, x, y, w, h, fill):
        self.view.create_rectangle(
            self.px(x),
            self.px(y),
            self.px(x + w),
            self.px(y + h),
            fill=fill,
            outline="",
        )

    def label(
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
            font=("Segoe UI", -self.px(size), "bold" if bold else "normal"),
            fill=color,
        )

    def button(self, x, y, w, title, action, *, chosen=False, dark=False):
        bg, fg = (SLATE, PAPER) if dark else ("#e3ebe6", INK)
        if chosen:
            bg, fg = (MINT, NAVY) if dark else (TEAL, PAPER)
        self.box(x, y, w, 36, bg)
        self.label(x + w / 2, y + 17, title, 15, fg, True, "center")
        self.buttons.append((x, y, x + w, y + 36, action))

    def click(self, event):
        x, y = event.x / self.scale, event.y / self.scale
        for a, b, c, d, action in self.buttons:
            if a <= x < c and b <= y < d:
                action()
                return
        if not self.future and self.report and 35 <= x < 1225 and 472 <= y <= 623:
            self.index = int((x - 35) * self.row["ticks"] / 1190)
            self.draw()

    def arrow(self, direction):
        if self.report and not self.future:
            self.index = max(0, min(self.row["ticks"] - 1, self.index + direction))
            self.draw()

    def launch(self, pace):
        if self.future:
            return
        if hasattr(self, "trace") and not self.trace.closed:
            self.trace.finish("restart", 0)
        self.trace = RunTrace(self.seed, True, session_id=self.session)
        if not self.stop:
            self.stop = start_for_window(self.trace, window=self)
        self.cancel.clear()
        self.issue = None
        self.progress = queue.SimpleQueue()
        self.loads = self.report["loads"] if self.report else [16, 32, 64]
        workers = self.report["workers"][1:] if self.report else [4, 16]
        self.ticks = self.report["ticks"] if self.report else TICKS
        self.total = len(self.loads) * (1 + len(workers)) * self.ticks + (
            3 * self.ticks if pace else 0
        )
        self.completed = 0
        self.last = "Starting local workers…"
        messages = self.progress
        self.future = self.pool.submit(
            measure,
            self.trace,
            self.seed,
            self.loads,
            workers,
            self.ticks,
            pace,
            lambda *args: messages.put(args),
            self.cancel,
        )
        self.poll()

    def poll(self):
        assert self.future is not None
        self.timer = None
        while not self.progress.empty():
            load, n, tick, pace = self.progress.get_nowait()
            self.completed += 1
            mode = f"paced at {pace}×" if pace else "uncapped"
            self.last = f"{load} pairs    /    {n} workers    /    {mode}    /    tick {tick} of {self.ticks}"
        if self.future.done():
            future, self.future = self.future, None
            try:
                self.accept(future.result())
            except (OSError, RuntimeError, ValueError, TimeoutError) as error:
                self.issue = (
                    "Stopped"
                    if self.cancel.is_set()
                    else f"Benchmark stopped ({type(error).__name__})"
                )
                self.draw()
            return
        self.draw()
        self.timer = self.root.after(125, self.poll)

    def accept(self, report):
        self.report = report
        self.loads = report["loads"]
        self.load = self.loads[-1]
        self.select(
            next(
                (r for r in report["rows"] if r["first_difference"]),
                fastest(report, self.load),
            )
        )

    def select(self, row):
        self.load = row["pairs"]
        self.row = row
        self.index = (row["first_difference"] or row["worst"])["tick"] - 1
        self.draw()

    def load_row(self, load):
        assert self.report is not None
        self.select(
            next(
                r
                for r in self.report["rows"]
                if r["pairs"] == load and r["workers"] == self.row["workers"]
            )
        )

    def speed(self, n):
        self.target = n
        self.draw()

    def draw(self):
        self.view.delete("all")
        self.buttons = []
        self.box(0, 0, W, 66, NAVY)
        for i, h in enumerate((17, 34, 24)):
            self.box(26 + i * 10, 49 - h, 7, h, MINT)
        self.label(68, 32, "CitiesSpire", 23, PAPER, True)
        self.label(223, 33, "Local scaling", 18, MINT)
        self.label(398, 33, f"Seed {self.seed}", 15, PAPER)
        if self.future:
            self.button(
                1088,
                15,
                144,
                "Stopping…" if self.cancel.is_set() else "Stop run",
                self.cancel.set,
                dark=True,
            )
            self.label(92, 306, "Measuring connected traffic", 28, INK, True)
            self.label(92, 354, self.last, 19, TEAL, True)
            self.box(92, 402, 1076, 14, LINE)
            self.box(92, 402, 1076 * self.completed / self.total, 14, TEAL)
            self.label(
                92,
                457,
                "Each worker count replays the same turns. The last three timed runs use real pacing if selected.",
                16,
                MUTED,
            )
            return
        self.button(904, 15, 144, "Run sweep", lambda: self.launch(False), dark=True)
        self.button(
            1058,
            15,
            174,
            "Sweep + pacing",
            lambda: self.launch(True),
            chosen=True,
            dark=True,
        )
        if self.issue:
            self.label(90, 328, self.issue, 26, RUST, True)
            self.label(90, 368, "Run sweep starts a clean comparison.", 17, MUTED)
            if self.report:
                self.button(90, 420, 186, "Previous results", self.return_to_report)
            return
        assert self.report is not None
        hw = self.report["hardware"]
        self.label(
            1232,
            96,
            f"{hw['cpu'][:52]}   ·   {hw['physical_cores'] or '?'} cores / {hw['logical_processors'] or '?'} threads   ·   Python {hw['python']}",
            14,
            MUTED,
            False,
            "e",
        )
        self.label(29, 105, "Load", 16, INK, True)
        stride = min(121, 470 // len(self.loads))
        for i, size in enumerate(self.loads):
            self.button(
                94 + i * stride,
                87,
                stride - 8,
                f"{size} pairs",
                lambda n=size: self.load_row(n),
                chosen=size == self.load,
            )
        self.label(29, 154, f"{2 * self.load} junctions", 24, INK, True)
        self.label(
            259,
            155,
            f"{self.row['peak_active']:,} active at peak    ·    {self.row['requested']:,} requested    ·    {self.row['transfers']:,} handoffs",
            16,
            MUTED,
        )
        self.label(931, 153, "Target", 15, MUTED, True)
        for i, rate in enumerate(TARGETS):
            self.button(
                997 + i * 80,
                135,
                73,
                f"{rate}×",
                lambda n=rate: self.speed(n),
                chosen=rate == self.target,
            )
        self.table()
        self.capacity()
        self.timeline()
        self.paced()

    def return_to_report(self):
        self.issue = None
        self.draw()

    def table(self):
        assert self.report is not None
        rows = [r for r in self.report["rows"] if r["pairs"] == self.load]
        headings = (
            (42, "Workers"),
            (174, "Median"),
            (282, "p95"),
            (484, "Ticks/s"),
            (620, "Est. speed"),
            (754, "Parity"),
        )
        for x, label in headings:
            self.label(x, 205, label, 14, MUTED, True, "w" if x == 42 else "e")
        for i, row in enumerate(rows):
            top = 224 + i * 42
            self.box(28, top, 743, 39, GREEN if self.row == row else LIGHT)
            self.buttons.append(
                (28, top, 771, top + 39, lambda selected=row: self.select(selected))
            )
            check = row["first_difference"]
            color = RUST if check else TEAL
            pace = row["targets"].get(str(self.target))
            self.label(44, top + 19, str(row["workers"]), 16, INK, True)
            for x, key in ((174, "median_ms"), (282, "p95_ms")):
                self.label(x, top + 19, f"{row[key]:.1f} ms", 15, INK, True, "e")
            self.box(301, top + 15, 92, 9, "#ccdcd5")
            self.box(
                301,
                top + 15,
                92 * min(1, row["p95_ms"] * self.target / 1000),
                9,
                RUST if check or not pace["p95_met"] else TEAL,
            )
            self.label(
                484, top + 19, f"{row['ticks_per_second']:.2f}", 15, INK, True, "e"
            )
            self.label(
                620,
                top + 19,
                f"{pace['capped_rate']:.2f}×" if pace else "Invalid",
                15,
                color,
                True,
                "e",
            )
            mark = (
                "Reference"
                if row["workers"] == 1
                else f"Diff at {check['tick']}"
                if check
                else f"{row['matched']} / {row['ticks']}"
            )
            self.label(754, top + 19, mark, 14, color, True, "e")
        self.label(
            29,
            406,
            "Select a row. Estimated speed includes idle time up to the target, with no catch-up.",
            14,
            MUTED,
        )

    def capacity(self):
        assert self.report is not None
        r = self.row
        limit = next(
            limit
            for limit in self.report["limits"]
            if limit["workers"] == r["workers"] and limit["target"] == self.target
        )
        self.box(795, 192, 437, 224, NAVY)
        self.label(
            815,
            218,
            f"{self.target}×   /   {r['workers']} workers   /   {1000 // self.target} ms budget",
            16,
            PAPER,
            True,
        )
        msg = {
            "first miss": "First p95 miss",
            "largest tested": "Largest load tested",
            "diverged": "Replay diverged",
        }[limit["status"]]
        self.label(
            815,
            254,
            f"{msg}   ·   {limit['pairs']} pairs",
            20,
            MINT if limit["status"] == "largest tested" else GOLD,
            True,
        )
        self.label(
            815,
            283,
            f"At that load   {limit['peak_active']:,} peak active   ·   {limit['p95_ms']:.1f} ms p95",
            14,
            PAPER,
        )
        self.box(815, 305, 396, 1, SLATE)
        self.label(815, 329, f"Selected load   ·   {r['pairs']} pairs", 15, MINT, True)
        self.label(
            815,
            359,
            f"{r['completed']:,} exited    {r['unfinished']:,} unfinished    {r['peak_queue']:,} peak queued",
            14,
            PAPER,
        )
        pace = r["targets"].get(str(self.target))
        self.label(
            815,
            390,
            f"{pace['overruns']} ticks over budget    ·    {r['trips_per_second']:.1f} exits/s uncapped"
            if pace
            else "Invalid result. Inspect the first mismatch.",
            14,
            PAPER,
        )

    def timeline(self):
        r = self.row
        sample = r["samples"][self.index]
        self.label(
            29,
            448,
            f"Tick {self.index + 1}    ·    {sample['elapsed_ns'] / 1e6:.2f} ms    ·    {sample['active']:,} active",
            19,
            INK,
            True,
        )
        self.label(
            1229,
            449,
            f"Slowest pair   #{sample['hot_index']}   ·   {sample['hot_ns'] / 1e6:.2f} ms    /    click a bar or use ← →",
            15,
            MUTED,
            False,
            "e",
        )
        step = 1190 / r["ticks"]
        ceiling = max(r["worst"]["elapsed_ns"] * 1.04, 1)
        for i, s in enumerate(r["samples"]):
            x = 35 + i * step
            if i == self.index:
                self.box(x, 470, step, 155, "#ceddd8")
            y = 621
            for key, color in (
                ("compute_ns", TEAL),
                ("encode_ns", BLUE),
                ("coordination_ns", ORANGE),
            ):
                h = s[key] * 142 / ceiling
                self.box(x + 1, y - h, max(1, step - 2), h, color)
                y -= h
            if not s["match"]:
                self.box(x, 471, step, 6, RUST)
        self.box(35, 621, 1190, 1, LINE)
        budget = SECOND / self.target
        if budget < ceiling:
            self.box(35, 621 - 142 * budget / ceiling, 1190, 2, RUST)
        for x, key, label, color in (
            (35, "compute_ns", "Simulation", TEAL),
            (367, "encode_ns", "JSON encoding", BLUE),
            (726, "coordination_ns", "Coordination and publication", ORANGE),
        ):
            self.box(x, 644, 12, 12, color)
            self.label(
                x + 20, 650, f"{label}    {sample[key] / 1e6:.2f} ms", 15, INK, True
            )
        self.label(
            35,
            679,
            "Stack shows the slowest worker plus residual wall time. The red line marks the budget when in range.",
            14,
            MUTED,
        )

    def paced(self):
        assert self.report is not None
        self.box(0, 707, W, 93, NAVY)
        rows = self.report["paced"]
        if rows and self.report["identical"]:
            title = f"Measured pacing    ·    {rows[0]['pairs']} pairs    ·    {rows[0]['workers']} workers"
            self.label(30, 735, title, 17, PAPER, True)
            for i, trial in enumerate(rows):
                self.label(
                    30 + i * 177,
                    772,
                    f"{trial['paced_target']}×   →   {trial['achieved']:.3f}×",
                    17,
                    MINT,
                    True,
                )
        elif self.report["identical"]:
            self.label(30, 736, "Uncapped sweep", 17, PAPER, True)
            self.label(
                30,
                769,
                "Sweep + pacing also measures real-time delivery at 1×, 2× and 4×.",
                15,
                MINT,
            )
        else:
            self.label(30, 736, "Replay divergence", 18, GOLD, True)
            self.label(
                30,
                769,
                "Timing cannot qualify this run. Inspect the saved turn pair.",
                15,
                PAPER,
            )
        totals = checkpoint(self.report)
        self.label(
            1230,
            737,
            f"{totals['matched']:,} / {totals['compared']:,} turns identical",
            20,
            MINT if self.report["identical"] else GOLD,
            True,
            "e",
        )
        self.label(
            1230,
            769,
            "Each pair shares traffic between two junctions.",
            14,
            PAPER,
            False,
            "e",
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--report",
        type=Path,
        help="inspect a local scaling_study.py report without starting new work",
    )
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()
    report = None
    if args.report:
        report = json.loads(args.report.read_bytes())
        if (
            report.get("schema") != FORMAT
            or not 1 <= len(report["loads"]) <= 5
            or not 2 <= len(report["workers"]) <= 4
        ):
            parser.error(
                "Choose a local capacity report with up to five loads and four worker counts"
            )
    root = tk.Tk()
    ScalingLab(root, report, seed=args.seed)
    root.mainloop()


if __name__ == "__main__":
    main()
