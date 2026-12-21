"""Inspect real queue and timing samples after a headless Rust trace check."""

import argparse
import tkinter as tk
from functools import partial

from comparison_window import GOLD, WASH, ComparisonWindow
from native_trace_playback import Playback
from native_trace_study import FAILED_AT, LAST, MODES, TOTAL, Study
from replay_demo import CYAN, INK, NAVY, PAPER
from report_canvas import SLATE, TEAL

BLUE = "#9cdafa"
CORAL = "#ffa68c"
FAINT = "#bed3dd"
GRID = "#345565"
BROWN = "#923613"
LABELS = ("Normal disk", "Slow disk", "Write failure")
COLUMNS = (
    ("Native", "native_ns"),
    ("Encode", "encode_ns"),
    ("Enqueue", "enqueue_ns"),
    ("Audit", "audit_ns"),
    ("Write", "write_ns"),
    ("Loop", "loop_ns"),
    ("Drain", "drain_ns"),
    ("Flush", "flush_ns"),
    ("Total", "total_ns"),
)


def ms(ns):
    value = ns / 1e6
    if ns == 0:
        return "0"
    return "<0.01" if value < 0.005 else f"{value:,.2f}"


def size(kib):
    return f"{kib:,} KiB" if kib < 1024 else f"{kib / 1024:.2f} MiB"


def note(d):
    if d.get("unavailable"):
        return "Showing earlier measurements. Check replay again after restoring the evidence."
    if d["fault"]:
        if d["complete"]:
            return "Traffic finished. The file stops at step 418 and lacks the last 716 records."
        if d["phase"] == "first_missing":
            return "Step 419 is the first missing line. All 26 trips still reach their exits."
        if d["failure_seen"]:
            return "The writer has stopped. The remaining traffic still runs to the same final state."
        return "A controlled write error will leave only the first 419 records in the file."
    if d["complete"]:
        return "The writer has drained and flushed. The file now matches every synchronous record."
    if d["phase"] == "last_commit":
        return "Traffic is finished. Completion of the recording still requires a drain and final flush."
    if d["phase"] == "peak_memory":
        return "Largest buffer footprint, including the line currently being written."
    if d["phase"] == "checkpoint":
        return "Truck 101 holds four claims. Compare committed records with completed writes."
    return "Storage can lag while the next traffic step runs. The timer stops at each simulation commit."


class NativeTraceWindow(ComparisonWindow):
    def __init__(self, root, study, *, directory=None):
        super().__init__(root, "Trace lab", study, Playback, directory)

    def position_label(self):
        return (
            "Writer finished"
            if self.p.complete
            else f"Step {self.p.step:,}   /   {LAST:,}"
        )

    def select(self, mode):
        self.cancel()
        self.p.select(mode)
        self.draw()

    def refresh(self):
        self.draw()
        if self.p.running:
            self.timer = self.root.after(9, self.advance)

    def check(self):
        self.cancel()
        self.p.verify()
        self.draw()

    def draw(self):
        self.view.delete("all")
        self.buttons.clear()
        self.header()
        s = self.study
        d = self.p.payload()["native_trace"]
        for i, (mode, label) in enumerate(zip(MODES, LABELS, strict=True)):
            self.button(
                24 + i * 144,
                80,
                136,
                label,
                partial(self.select, mode),
                active=s.mode == mode,
            )
        extra = ("First missing", FAILED_AT) if d["fault"] else ("Peak memory", s.peak)
        for i, (label, at) in enumerate(
            (
                ("Start", 0),
                ("Checkpoint", 418),
                extra,
                ("Last commit", LAST),
                ("Finish", TOTAL),
            )
        ):
            self.button(
                515 + 158 * i,
                80,
                149,
                label,
                partial(self.seek, at),
                active=at == self.p.step,
            )
        self.history(d)
        self.stopwatch(d)
        self.text(24, 479, note(d), 17, INK, True)
        self.text(
            1296, 479, f"{d['completed']} / 26 trips finished", 16, TEAL, True, "e"
        )
        self.timings(d)
        self.status(d)

    def history(self, d):
        self.box(24, 149, 724, 306, NAVY)
        color = CORAL if d["fault"] else CYAN
        for i, (label, value, ink) in enumerate(
            (
                ("Committed", f"{d['committed']:,}", GOLD),
                ("Written", f"{d['written']:,}", color),
                ("Unwritten", f"{d['unwritten']:,}", PAPER),
                (
                    "Charged buffers" if d["failure_seen"] else "Queue memory",
                    size(d["buffer_kib"]),
                    PAPER,
                ),
            )
        ):
            x = 48 + i * 166
            self.text(x, 177, label, 14, FAINT)
            self.text(x, 205, value, 23, ink, True)
        x0, y0, w, h = 100, 396, 618, 150

        def xcoord(k):
            return x0 + w * k / LAST

        def ycoord(k):
            return y0 - h * k / TOTAL

        for y in (0, 500, 1000, TOTAL):
            self.box(x0, ycoord(y), w, 1, GRID)
            self.text(x0 - 10, ycoord(y), f"{y:,}", 12, FAINT, False, "e")
        for step in (0, 418, 800, LAST):
            self.text(xcoord(step), 412, f"{step:,}", 12, FAINT, False, "center")

        def line(points, ink, width):
            self.view.create_line(
                *(self.px(v) for pt in points for v in pt),
                fill=ink,
                width=max(1, self.px(width)),
            )

        line([(x0, y0), (xcoord(LAST), ycoord(TOTAL))], GOLD, 2)
        samples = self.study.samples
        path = [(xcoord(k), ycoord(samples[k][5])) for k in range(0, TOTAL, 3)]
        line(path, color, 2)
        mark = xcoord(d["movement"])
        self.box(mark - 1, 236, 2, 161, "#7398ab")
        for count, ink in ((d["committed"], GOLD), (d["written"], color)):
            y = ycoord(count)
            self.view.create_oval(
                self.px(mark - 5),
                self.px(y - 5),
                self.px(mark + 5),
                self.px(y + 5),
                fill=ink,
                outline=PAPER,
            )
        self.text(
            48,
            437,
            "Lines by movement step    ·    Markers show the selected sample or final file.",
            13,
            FAINT,
        )

    def stopwatch(self, d):
        s = self.study
        self.box(762, 149, 534, 306, WASH)
        self.text(784, 177, "Time until the traffic loop stops", 19, TEAL, True)
        hint = {
            "queued": "Normal writes",
            "slow": "8 ms delay every 16 lines",
            "failed": "Queued run stops writing after 419 lines",
        }[s.mode]
        self.text(784, 207, hint, 15, SLATE)
        rows = (
            ("No trace", s.report["baseline"], "#648295"),
            ("Synchronous", s.sync, "#a35e28"),
            ("Queued", s.run, TEAL),
        )
        scale = max(r["loop_ns"] for _, r, _ in rows)
        for i, (label, r, c) in enumerate(rows):
            y = 248 + 43 * i
            self.text(784, y, label, 15, INK, True)
            self.box(905, y - 7, 245, 15, "#d8e5e2")
            self.box(905, y - 7, 245 * r["loop_ns"] / scale, 15, c)
            self.text(1276, y, ms(r["loop_ns"]) + " ms", 15, INK, True, "e")
        self.box(784, 361, 491, 1, "#c6d9d7")
        self.text(784, 387, "Queue peaks", 15, SLATE)
        self.text(
            1276,
            387,
            f"{d['peak_lines']:,} lines   /   {size(d['peak_kib'])}",
            16,
            TEAL,
            True,
            "e",
        )
        worst = max(s.run["producer_tick_ns"])
        self.text(784, 421, "Worst queued loop tick", 15, SLATE)
        self.text(1276, 421, f"{ms(worst)} ms", 16, INK, True, "e")

    def timings(self, d):
        self.box(24, 507, 1272, 214, WASH)
        self.text(44, 533, "Full run   /   milliseconds", 17, TEAL, True)
        self.text(
            1275,
            533,
            f"{d['workers']} traffic worker"
            + ("s" if d["workers"] > 1 else "")
            + "    ·    1,135 movement steps",
            15,
            SLATE,
            False,
            "e",
        )
        for i, (label, _) in enumerate(COLUMNS):
            self.text(315 + 120 * i, 565, label, 14, SLATE, True, "e")
        s = self.study
        for i, (name, r) in enumerate(
            (
                ("No trace", s.report["baseline"]),
                ("Synchronous", s.sync),
                ("Queued", s.run),
            )
        ):
            y = 595 + i * 34
            if i == 2:
                self.box(34, y - 16, 1252, 32, NAVY)
            col = CYAN if i == 2 else INK
            self.text(44, y, name, 15, col, True)
            for j, (_, key) in enumerate(COLUMNS):
                txt = ms(r[key])
                if (
                    (i == 0 and key not in ("loop_ns", "native_ns", "total_ns"))
                    or (i == 1 and key in ("enqueue_ns", "drain_ns"))
                    or (i == 2 and d["fault"] and key == "flush_ns")
                ):
                    txt = "—"
                self.text(315 + 120 * j, y, txt, 15, col, i == 2, "e")
        self.text(
            44,
            699,
            "Native ends at commit. Loop includes recording work on the traffic thread. Background writes overlap the loop and drain.",
            14,
            SLATE,
        )

    def status(self, d):
        if d.get("unavailable"):
            title, detail, ink = (
                "Verification failed",
                "The stored evidence is missing, inconsistent or changed.",
                BROWN,
            )
        elif d["fault"]:
            title = "Incomplete recording"
            detail = (
                (
                    "Prefix verified"
                    if d.get("prefix_verified")
                    else "Controlled write error"
                )
                + "    ·    419 of 1,135 lines saved. All generated movement records match the reference digest."
            )
            ink = BROWN
        else:
            title = "Replay verified" if d.get("verified") else "Exact replay"
            detail = "1,135 / 1,135 records match the synchronous file byte for byte after the final flush."
            ink = TEAL
        self.text(24, 755, title, 19, ink, True)
        self.text(24, 787, detail, 16, INK)
        self.text(
            24,
            839,
            "Synthetic bridge commute    ·    Audit checks generated bytes    ·    Peak memory counts line buffers in flight    ·    Total includes writer shutdown",
            14,
            SLATE,
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "directory", help="New or existing --trace-check evidence directory"
    )
    args = parser.parse_args()
    try:
        study = Study(args.directory)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    root = tk.Tk()
    NativeTraceWindow(root, study)
    root.mainloop()


if __name__ == "__main__":
    main()
