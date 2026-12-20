"""Inspect a measured scaling sweep without timing the viewer or redraws."""

import argparse
import tkinter as tk
from functools import partial

from comparison_window import GOLD, WASH, ComparisonWindow
from intake_study import build
from native_scaling_playback import Playback, Study
from native_scaling_study import LOADS, ROWS, load, sweep
from replay_demo import CYAN, INK, NAVY, PAPER
from report_canvas import SLATE, TEAL

SIZES = ("Small", "Medium", "Large")
BLUE = "#93d6fc"
CORAL = "#ffab91"
FAINT = "#bad1da"
GRID = "#314e5c"
MICS = ("throughput", "rate", "worst_ms", "peak_mib")
PLOTS = (
    ("Vehicle updates", "M / wall s", CYAN, 1e6),
    ("Simulated seconds", "per wall s", BLUE, 1),
    ("Worst tick", "ms", CORAL, 1),
    ("Peak process memory", "MiB", GOLD, 1),
)


def number(x):
    if x is None:
        return "n/a"
    if x >= 100:
        return f"{x:,.0f}"
    return f"{x:.3f}" if x < 1 else f"{x:.2f}"


class NativeScalingWindow(ComparisonWindow):
    def __init__(self, root, study, *, directory=None):
        super().__init__(root, "CPU scaling", study, Playback, directory)

    def position_label(self):
        return f"Workers   {self.p.step}   /   {self.p.end}"

    def select(self, size):
        self.cancel()
        self.p.select(size)
        self.draw()

    def refresh(self):
        self.draw()
        if self.p.running:
            self.timer = self.root.after(880 // self.p.speed, self.advance)

    def check(self, inject=False):
        self.cancel()
        self.p.verify(inject)
        self.draw()

    def draw(self):
        self.view.delete("all")
        self.buttons.clear()
        self.header()
        s = self.study
        p = self.p
        for i, label in enumerate(SIZES):
            n = LOADS[i]
            self.button(
                24 + 112 * i,
                80,
                104,
                label,
                partial(self.select, n),
                active=s.size == n,
            )
        for i, (label, k) in enumerate(
            (
                ("1 worker", 1),
                ("2 workers", 2),
                ("First dip", s.dip),
                ("Fastest", s.fastest),
                ("Max tested", s.end),
            )
        ):
            if 1 <= k <= s.end:
                self.button(
                    379 + i * 128,
                    80,
                    120,
                    label,
                    partial(self.seek, k),
                    active=k == p.step,
                )
        self.button(
            1036,
            80,
            125,
            "Test drift",
            partial(self.check, True),
            active=bool(p.proof and p.proof["injected"]),
        )
        self.button(1171, 80, 125, "Restore", self.check)
        t = s.traffic
        self.text(24, 160, f"{s.size} connected merges", 23, INK, True)
        self.text(
            355,
            160,
            f"{t['requested']:,} trips     /     {t['peak_active']:,} peak active     /     {t['transfers']:,} link transfers",
            16,
            SLATE,
        )
        self.text(
            1296,
            160,
            f"{t['completed']:,} finished    ·    {t['requested'] - t['completed']:,} unfinished",
            16,
            TEAL,
            True,
            "e",
        )
        for i, (key, settings) in enumerate(zip(MICS, PLOTS, strict=True)):
            self.plot(24 + 420 * (i % 2), 190 + 240 * (i // 2), key, *settings)
        self.detail()
        self.footer()

    def plot(self, x, y, key, label, unit, color, divisor):
        self.box(x, y, 408, 228, NAVY)
        self.text(x + 19, y + 24, label, 17, PAPER, True)
        values = [
            r[key] / divisor if r[key] is not None else None for r in self.study.rows
        ]
        value = values[self.p.step - 1]
        self.text(x + 390, y + 25, number(value), 21, color, True, "e")
        self.text(x + 390, y + 49, unit, 13, FAINT, False, "e")
        self.text(
            x + 19,
            y + 48,
            "Higher is better" if key in ("rate", "throughput") else "Lower is better",
            13,
            FAINT,
        )
        measured = [v for v in values if v is not None]
        if not measured:
            self.text(
                x + 204,
                y + 136,
                "No peak memory readings",
                16,
                FAINT,
                False,
                "center",
            )
            return
        if len(measured) != len(values):
            self.text(x + 206, y + 48, "× missing", 13, FAINT, False, "center")
        top = max(measured) * 1.06 or 1
        left = x + 63
        bottom = y + 183
        width = 323
        count = len(values)
        stride = width / max(1, count - 1)
        for fraction in (0, 0.5, 1):
            yy = bottom - 114 * fraction
            self.box(left, yy, width, 1, GRID)
            self.text(
                left - 8,
                yy,
                number(top * fraction) if fraction else "0",
                12,
                FAINT,
                False,
                "e",
            )
        selected = left + (self.p.step - 1) * stride
        self.box(selected - 1, y + 64, 2, 120, "#557886")
        previous = None
        for i, v in enumerate(values, 1):
            px = left + (i - 1) * stride
            edge = min(stride / 2, 17)
            self.buttons.append(
                (px - edge, y + 60, px + edge, bottom + 11, partial(self.seek, i))
            )
            if v is None:
                self.text(px, bottom - 9, "×", 13, FAINT, False, "center")
                previous = None
                continue
            py = bottom - 114 * v / top
            point = (self.px(px), self.px(py))
            if previous:
                self.view.create_line(
                    *previous, *point, fill=color, width=max(1, self.px(2))
                )
            previous = point
            r = 5 if i == self.p.step else 2.6
            self.view.create_oval(
                self.px(px - r),
                self.px(py - r),
                self.px(px + r),
                self.px(py + r),
                fill=color,
                outline=PAPER if r == 5 else color,
            )
        labels = {1, count}
        if count > 4:
            labels.update(1 + round((count - 1) * i / 4) for i in (1, 2, 3))
        for n in labels:
            self.text(
                left + (n - 1) * stride, y + 197, str(n), 13, FAINT, False, "center"
            )
        self.text(left + width / 2, y + 217, "Workers", 12, FAINT, False, "center")

    def detail(self):
        s = self.study
        r = self.p.current
        limit = s.rows[s.fastest - 1]
        self.box(864, 190, 432, 468, WASH)
        self.text(
            886,
            218,
            f"{r['workers']} worker" + ("s" if r["workers"] != 1 else ""),
            20,
            INK,
            True,
        )
        self.text(1272, 218, f"{r['speedup']:.2f}× vs 1", 20, TEAL, True, "e")
        self.text(886, 258, "Fastest median", 16, SLATE)
        self.text(
            1272, 258, f"{s.fastest}   ·   {limit['speedup']:.2f}×", 18, TEAL, True, "e"
        )
        self.text(886, 289, "First flat or slower", 16, SLATE)
        self.text(
            1272, 289, f"{s.dip} workers" if s.dip else "None", 16, INK, True, "e"
        )
        self.box(886, 311, 386, 1, "#c3d3ce")
        for i, (title, val) in enumerate(
            (
                ("Native loop · 90 ticks", f"{r['median_ms']:.2f} ms"),
                ("Dispatch + work + gather", f"{r['dispatch_ms']:.2f} ms"),
                ("Ordered commit", f"{r['commit_ms']:.2f} ms"),
                ("95th percentile tick", f"{r['p95_ms']:.3f} ms"),
                ("Worst · trial / tick", f"{r['worst_trial']} / {r['worst_tick']}"),
                ("Launch + other process time", f"{r['outside_ms']:.2f} ms"),
                ("Python adapter", f"{r['client_ms']:.2f} ms"),
            )
        ):
            self.text(886, 336 + i * 30, title, 15, SLATE)
            self.text(1272, 336 + i * 30, val, 16, INK, True, "e")
        self.box(886, 540, 386, 1, "#c3d3ce")
        self.text(886, 566, "Live ownership change", 16, TEAL, True)
        self.text(
            886,
            596,
            f"{r['shifted']:,} vehicles moved   ·   {r['changing']} changing lanes",
            15,
            INK,
        )
        self.text(
            886, 627, f"{r['transfers']:,} link transfers crossed workers", 15, INK
        )

    def footer(self):
        s = self.study
        host = s.report["host"]
        proof = self.p.proof
        self.box(24, 678, 1272, 118, NAVY)
        if proof and proof.get("unavailable"):
            title, detail, color = (
                "Check unavailable",
                "No fresh comparison was confirmed. Try Check replay again.",
                CORAL,
            )
        elif proof and not proof["passed"]:
            first = proof["first"]
            title = (
                "Test drift detected"
                if proof.get("expected_fault")
                else "Replay mismatch"
            )
            detail = (
                f"First difference at step {first['tick']:,}    ·    {first['field'][:50]}    ·    {first['expected']} → {first['actual']}"
                if proof.get("expected_fault")
                else f"Step {first['tick']:,}    ·    Both records retained"
            )
            color = CORAL
        else:
            title = f"{ROWS:,} / {ROWS:,} steps " + (
                "verified again" if proof else "matched"
            )
            detail = f"One worker vs {self.p.step}    ·    {len(s.report['rows']):,} configurations verified    ·    identical traffic counts in every timed trial"
            color = CYAN
        self.text(45, 708, title, 20, color, True)
        self.text(45, 739, detail, 15, PAPER)
        self.text(
            45,
            769,
            "Play visits measured counts. Select a point or use ← / →. Check replay compares fresh Rust runs.",
            14,
            FAINT,
        )
        self.box(875, 697, 1, 82, GRID)
        self.text(895, 707, host["cpu"][:38], 16, PAPER, True)
        self.text(
            895,
            739,
            f"{host['physical_cores'] or '?'} physical    ·    {host['logical_processors'] or '?'} logical    ·    {host['worker_limit']} available",
            14,
            PAPER,
        )
        self.text(
            895, 768, "Unpinned    ·    Scheduler placement unobserved", 14, FAINT
        )
        self.text(
            24,
            821,
            f"Each point uses {s.report['repeats']} fresh trials. Rates use median native time. Worst tick and memory use the highest sample. Peak active is measured at tick boundaries.",
            14,
            SLATE,
        )
        self.text(
            24,
            849,
            "Synthetic traffic    ·    12 movement steps per simulated second    ·    Replay comparison, rendering and disk output are outside the native timer.",
            14,
            SLATE,
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", type=str, help="Open an existing measured report")
    args = parser.parse_args()
    exe = build()
    data = load(args.report) if args.report else sweep(exe=exe)
    root = tk.Tk()
    NativeScalingWindow(root, Study(data, exe))
    root.mainloop()


if __name__ == "__main__":
    main()
