"""Native lab. Inspect the same live leader query under Python and Rust."""

import argparse
import platform
import subprocess
import tkinter as tk
from concurrent.futures import ThreadPoolExecutor

from choice_flow import LENGTH, MERGE_END
from demo_window import Anchor, fit_demo
from native_lab import benchmark
from native_playback import Playback
from native_study import Study
from playtest_watch import start_for_window
from replay_demo import INK, LINE, MINT, NAVY, PAPER

W, H = 1320, 874
SLATE = "#234251"
SOFT = "#deebe6"
WASH = "#eef3ee"
GOLD = "#ffcb73"
RUST = "#8a321a"
TEAL = "#005850"
MUTED = "#354e54"
PROBES = ("Behind truck", "Two lanes", "Open lane")
TITLES = {"python": "Python", "rust": "Rust"}


def vehicle(query, slot):
    return next(v for v in query.positions if v[0] == slot)


def answer(q):
    if q.leader is None:
        return "Clear"
    body = vehicle(q, q.leader)
    return f"{body[3].title()} #{q.leader}"


def probes(queries):
    """Pick real calls from the solo trace, preserving their original order."""
    samples = [(i, q) for i, q in enumerate(queries) if q.slot == 0 and q.positions]

    def nearest(step, test):
        hits = [(i, q) for i, q in samples if test(q)]
        if not hits:
            raise ValueError("The lane fixture has no matching probe")
        return min(hits, key=lambda item: abs(item[1].step - step))[0]

    return (
        nearest(
            140, lambda q: q.lane == 2 and q.leader == 1 and len(vehicle(q, 0)[2]) == 1
        ),
        nearest(190, lambda q: q.lane == 1 and len(vehicle(q, 0)[2]) == 2),
        nearest(330, lambda q: q.leader is None and q.lane in vehicle(q, 0)[2]),
    )


def prepare(seed):
    study = Study(seed)
    return study, study.inject() if study.result["passed"] else None


class NativeWindow:
    """Inputs are query-time lane reservations. Benchmarks replay unobserved trials."""

    def __init__(self, root, seed=42, *, directory=None, prepared=None):
        self.root = root
        self.seed = seed
        self.directory = directory
        root.title("CitiesSpire  ·  Native lab")
        self.scale = fit_demo(root, W, H)
        root.resizable(False, False)
        self.view = tk.Canvas(
            root, width=self.px(W), height=self.px(H), bg=PAPER, highlightthickness=0
        )
        self.view.pack(expand=True)
        self.view.bind("<Button-1>", self.click)
        self.view.bind(
            "<Motion>",
            lambda e: self.view.configure(cursor="hand2" if self.target(e) else ""),
        )
        root.protocol("WM_DELETE_WINDOW", self.close)
        self.pool = ThreadPoolExecutor(max_workers=1)
        self.reader = None
        self.buttons = []
        self.future = None
        self.selected = 0
        self.timings = None
        self.failure = None
        if prepared is not None:
            self.ready(prepared)
        else:
            self.box(0, 0, W, H, NAVY)
            self.text(62, 342, "CitiesSpire   /   Native lab", 33, MINT, True)
            self.text(
                62,
                408,
                "Compiling the Rust lookup and comparing four Lane lab policies…",
                20,
                PAPER,
            )
            self.future = self.pool.submit(prepare, seed)
            self.poll(self.ready)

    def poll(self, done):
        if self.future is None:
            return
        if not self.future.done():
            self.root.after(60, self.poll, done)
            return
        finished, self.future = self.future, None
        try:
            result = finished.result()
        except (
            OSError,
            RuntimeError,
            ValueError,
            subprocess.CalledProcessError,
        ) as exc:
            self.failure = str(type(exc).__name__)
            if self.reader is None:
                self.box(0, 380, W, 152, NAVY)
                self.text(
                    62,
                    406,
                    f"Could not start the comparison   /   {self.failure}",
                    21,
                    GOLD,
                    True,
                )
                self.text(
                    62,
                    450,
                    "Check rustc and the system linker. Run native_lab.py for diagnostics.",
                    17,
                    PAPER,
                )
            else:
                self.draw()
            return
        done(result)

    def ready(self, pair):
        self.study, self.fault = pair
        self.p = Playback(self.study, self.directory)
        self.reader = start_for_window(self.p.trace, window=self)
        if not self.study.result["passed"]:
            diff = self.study.result["first_difference"] or {}
            self.box(0, 0, W, H, NAVY)
            self.text(
                50, 350, "Real replay difference   /   Evidence saved", 28, GOLD, True
            )
            self.text(
                50, 420, f"Step {diff.get('step')}    {diff.get('field')}", 20, PAPER
            )
            self.p.show("rust", 0, "compare", self.study.result)
            return
        self.samples = probes(self.study.queries["solo"])
        self.show("inspect", backend="python")

    def close(self):
        if self.reader is not None:
            self.p.close()
            self.reader.set()
        self.pool.shutdown(wait=False, cancel_futures=True)
        self.root.destroy()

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

    def text(self, x, y, s, size=15, color=INK, bold=False, anchor: Anchor = "w"):
        self.view.create_text(
            self.px(x),
            self.px(y),
            text=s,
            fill=color,
            anchor=anchor,
            font=("Segoe UI", -self.px(size), "bold" if bold else "normal"),
        )

    def button(self, x, y, w, label, fn, *, active=False, dark=False):
        fill, fg = (SLATE, PAPER) if dark else (SOFT, INK)
        if active:
            fill, fg = (MINT, NAVY) if dark else (TEAL, PAPER)
        self.box(x, y, w, 36, fill)
        self.text(x + w / 2, y + 17, label, 15, fg, True, "center")
        self.buttons.append((x, y, x + w, y + 36, fn))

    def target(self, event):
        x, y = event.x / self.scale, event.y / self.scale
        return next(
            (fn for a, b, c, d, fn in self.buttons if a <= x < c and b <= y < d), None
        )

    def click(self, event):
        if fn := self.target(event):
            fn()

    def pair(self, index):
        i = self.samples[index]
        return self.study.queries["solo"][i], self.study.native_queries["solo"][i]

    @property
    def current(self):
        return self.pair(self.selected)[int(self.p.backend == "rust")]

    def show(self, proof, *, backend=None, selected=None):
        if self.future is not None:
            return
        if selected is not None:
            self.selected = selected
        backend = backend or self.p.backend
        current = self.pair(self.selected)[int(backend == "rust")]
        data = dict(
            self.study.result,
            probe_slot=current.slot,
            lane=current.lane,
            leader=current.leader,
        )
        if proof == "fault":
            data.update(fault_step=self.fault["step"], detected=self.fault["detected"])
        if proof == "benchmark" and self.timings:
            data.update(
                python_us=self.timings["python_us"], rust_us=self.timings["rust_us"]
            )
        self.p.show(backend, current.step, proof, data)
        self.draw()

    def measure(self):
        if self.future is not None:
            return
        self.failure = None
        self.future = self.pool.submit(benchmark, self.study)
        self.draw()
        self.poll(self.measured)

    def measured(self, timings):
        self.timings = timings
        self.show("benchmark")

    def draw(self):
        self.view.delete("all")
        self.buttons.clear()
        self.header()
        self.road()
        self.audit()
        self.proof()

    def header(self):
        p = self.p
        self.box(0, 0, W, 64, NAVY)
        for i, h in enumerate((17, 33, 25)):
            self.box(22 + i * 10, 48 - h, 7, h, MINT)
        self.text(62, 31, "CitiesSpire", 22, PAPER, True)
        self.text(214, 32, "Native lab", 19, MINT)
        self.text(361, 31, "Inspect", 15, PAPER, True)
        for i, (k, v) in enumerate(TITLES.items()):
            self.button(
                446 + 110 * i,
                14,
                101,
                v,
                lambda k=k: self.show("inspect", backend=k),
                active=p.backend == k,
                dark=True,
            )
        self.button(
            713,
            14,
            117,
            "Compare",
            lambda: self.show("compare"),
            active=p.proof == "compare",
            dark=True,
        )
        self.button(
            841,
            14,
            172,
            "Inject mismatch",
            lambda: self.show("fault", selected=1),
            active=p.proof == "fault",
            dark=True,
        )
        self.button(1024, 14, 110, "Restore", lambda: self.show("compare"), dark=True)
        self.button(
            1146,
            14,
            151,
            "Benchmark",
            self.measure,
            active=self.future is not None or p.proof == "benchmark",
            dark=True,
        )
        self.box(0, 64, W, 64, WASH)
        self.text(23, 95, "Driver #0", 16, INK, True)
        for i, label in enumerate(PROBES):
            self.button(
                142 + i * 156,
                78,
                147,
                label,
                lambda i=i: self.show("inspect", selected=i),
                active=i == self.selected,
            )
        self.text(678, 95, "Lane lab    /    Only #0 may pass", 15, MUTED)
        self.text(
            1294,
            95,
            f"Step {p.step}    ·    Seed {self.study.seed}",
            15,
            INK,
            True,
            "e",
        )

    def road(self):
        q = self.current
        x0 = 155
        width = 1115

        def px(s):
            return x0 + width * s / LENGTH

        self.text(24, 160, f"Who is ahead in lane {q.lane}?", 22, INK, True)
        self.text(
            1295,
            160,
            f"{TITLES[self.p.backend]} returns   /   {answer(q)}",
            20,
            TEAL,
            True,
            "e",
        )
        for i, label in enumerate(("Left", "Right", "Feeder"), 1):
            top = 193 + (i - 1) * 66
            size = width if i < 3 else px(MERGE_END) - x0
            self.box(x0, top, size, 63, SLATE if q.lane == i else "#394f5b")
            self.text(
                24, top + 30, f"{i}   {label}", 15, TEAL if q.lane == i else INK, True
            )
            if i == q.lane:
                self.box(x0 - 8, top, 7, 63, TEAL)
            for slot, front, lanes, kind, length in q.positions:
                if i not in lanes:
                    continue
                x = px(front - length)
                w = px(front) - x
                own = slot == q.slot
                chosen = slot == q.leader and q.lane == i
                color = MINT if own else GOLD if chosen else "#b6c7ca"
                h = 21 if kind == "truck" else 16
                self.box(x, top + 36 - h / 2, w, h, color)
                self.box(x + w - 6, top + 36 - h / 2 + 1, 4, h - 2, NAVY)
                if kind == "truck":
                    self.box(x + w - 10, top + 36 - h / 2, 1, h, NAVY)
                if own or chosen:
                    self.text(
                        x + w / 2, top + 13, f"#{slot}", 13, PAPER, True, "center"
                    )
        self.text(
            682, 345, "Each row shows occupancy when the query ran.", 15, INK, True
        )
        self.text(
            682, 371, "A car changing lanes reserves space in both rows.", 14, MUTED
        )
        for i, (color, label) in enumerate(
            (
                (MINT, "Driver #0"),
                (GOLD, "Nearest leader"),
                ("#b6c7ca", "Other traffic"),
            )
        ):
            x = 25 + i * 171
            self.box(x, 416, 17, 12, color)
            self.text(x + 26, 421, label, 14, INK)
        self.text(
            1294,
            422,
            "Eastbound    →    Front position in map units",
            14,
            MUTED,
            False,
            "e",
        )
        self.box(23, 451, 1274, 1, LINE)

    def audit(self):
        x = 23
        self.text(x, 480, "The same lookup in both engines", 20, INK, True)
        self.text(786, 481, "Recorded inputs", 14, MUTED, False, "e")
        self.box(x, 510, 766, 33, NAVY)
        for xx, label in (
            (37, "Moment"),
            (205, "Step"),
            (301, "Lane"),
            (386, "#0 front"),
            (520, "Python"),
            (668, "Rust"),
        ):
            self.text(xx, 526, label, 14, PAPER, True)
        for i, label in enumerate(PROBES):
            left, right = self.pair(i)
            y = 543 + i * 47
            self.box(x, y, 766, 46, SOFT if i == self.selected else WASH)
            if i == self.selected:
                self.box(x, y, 5, 46, TEAL)
            for xx, value in (
                (37, label),
                (205, left.step),
                (301, left.lane),
                (386, f"{vehicle(left, 0)[1]:.3f}"),
                (520, answer(left)),
                (668, answer(right)),
            ):
                self.text(
                    xx,
                    y + 22,
                    str(value),
                    15,
                    TEAL if xx >= 520 else INK,
                    i == self.selected or xx >= 520,
                )
        self.text(
            x,
            714,
            "Ignore the driver asking. Check only vehicles that hold the queried lane.",
            15,
            INK,
        )
        self.text(
            x,
            741,
            "Choose the nearest front at or ahead of #0. The lower slot wins an exact tie.",
            15,
            INK,
        )
        self.text(
            x,
            768,
            "The lookup uses full binary64 positions. Only these labels round for display.",
            14,
            MUTED,
        )
        self.box(x, 793, 766, 1, LINE)
        self.text(
            x,
            816,
            f"Reference    /    Python {platform.python_version()}     ·     {self.study.library.toolchain.splitlines()[0]}",
            14,
            INK,
            True,
        )
        self.text(
            x,
            844,
            "Only the leader search runs in Rust. Python still advances every vehicle.",
            14,
            MUTED,
        )

    def proof(self):
        x = 842
        self.box(818, 464, W - 818, H - 464, NAVY)
        proof = self.p.proof
        result = self.study.result
        self.text(x, 496, "Replay check   /   All four policies", 20, MINT, True)
        for i, (label, metric, total) in enumerate(
            (
                ("Leader lookups", "matched_queries", "queries"),
                ("Committed steps", "matched_steps", "steps"),
            )
        ):
            y = 541 + i * 37
            self.text(x, y, label, 16, PAPER)
            self.text(
                1294, y, f"{result[metric]:,} / {result[total]:,}", 19, MINT, True, "e"
            )
        self.box(x, 608, 451, 1, SLATE)
        if self.failure:
            self.text(x, 642, "Could not measure the replay", 18, GOLD, True)
            self.text(x, 680, self.failure, 15, PAPER)
        elif self.future is not None:
            self.text(x, 642, "Timing four pairs of runs…", 18, GOLD, True)
            self.text(
                x, 680, "Alternating Python and Rust on the same requests.", 15, PAPER
            )
            self.text(
                x, 717, "Includes maintaining the native copy of traffic.", 15, MINT
            )
        elif proof == "benchmark" and self.timings is not None:
            report = self.timings
            ref = report["python_us"]
            native = report["rust_us"]
            self.text(
                x,
                637,
                f"Median replay time   /   {report['pairs']} pairs",
                17,
                PAPER,
                True,
            )
            for i, (label, us) in enumerate((("Python", ref), ("Rust", native))):
                y = 676 + 39 * i
                self.text(x, y, label, 15, PAPER, True)
                self.box(
                    x + 83,
                    y - 6,
                    231 * us / max(ref, native),
                    13,
                    GOLD if i == 0 else MINT,
                )
                self.text(1294, y, f"{us / 1000:,.1f} ms", 15, PAPER, True, "e")
            change = (native - ref) * 100 / ref
            self.text(
                x,
                756,
                f"With Rust    {change:+.1f}% elapsed time",
                17,
                MINT if change <= 0 else GOLD,
                True,
            )
            self.text(
                x, 796, "Includes state updates and calls across languages.", 15, PAPER
            )
            self.text(x, 823, "Excludes compiler, drawing and JSON checks.", 15, PAPER)
        elif proof == "fault":
            f = self.fault
            self.text(
                x,
                640,
                f"Test copy   /   First difference at step {f['step']}",
                18,
                GOLD,
                True,
            )
            self.text(x, 678, f["field"], 16, PAPER)
            self.text(x, 720, f"{f['expected']}    →    {f['actual']}", 21, GOLD, True)
            self.text(
                x, 770, "One position in a copy changed by one map unit.", 15, PAPER
            )
            self.text(x, 799, "The original recordings still agree.", 15, PAPER)
            self.text(
                x, 839, "Restore returns to the clean comparison.", 15, MINT, True
            )
        else:
            self.text(
                x,
                640,
                "All checks passed"
                if proof == "compare"
                else "Inspect a recorded query",
                18,
                PAPER,
                True,
            )
            lines = (
                (
                    "Every return value agrees in order.",
                    "The two instrumented runs also match the original",
                    "Python record stream byte for byte.",
                    "Inject mismatch tests the checker on a copy.",
                )
                if proof == "compare"
                else (
                    "Switch between Python and Rust above.",
                    "Two lanes shows the same driver reserving",
                    "both lanes while the lookup checks just one.",
                    "Compare shows the full replay result.",
                )
            )
            for i, line in enumerate(lines):
                self.text(x, 686 + i * 39, line, 15, MINT if i == 3 else PAPER, i == 3)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--minimized", action="store_true")
    args = parser.parse_args()
    root = tk.Tk()
    if args.minimized:
        root.iconify()
    NativeWindow(root, args.seed)
    root.mainloop()


if __name__ == "__main__":
    main()
