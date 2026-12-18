"""Compare the costs and benefits of three levels of live guidance."""

import tkinter as tk

from adoption_study import arguments, study
from policy_demo import GROUPS, PALE, draw_groups, show_trips
from replay_demo import INK, MINT, MUTED, NAVY, PAPER, RUST, TEAL, ExperimentWindow

GROUP_TOP = 404
ROW_TOP = 195
ROW_HEIGHT = 43


def headline(summary):
    _, mid, full = summary["common_saved"]
    if summary["pattern"] == "unavailable":
        return "No trips finished in all three runs"
    if summary["pattern"] == "sign_change":
        return (
            "Savings become losses at 100%"
            if mid > 0
            else "Losses become savings at 100%"
        )
    if full == mid:
        return "30% and 100% have equal net travel time"
    if full > mid:
        return f"100% took {full - mid:.2f} fewer travel ticks than 30%"
    return f"30% took {mid - full:.2f} fewer travel ticks than 100%"


class AdoptionWindow(ExperimentWindow):
    def __init__(self, root, seed=42, workers=4):
        self.workers = workers
        self.selected = 1
        super().__init__(root, seed, "Guidance adoption", 700)

    def submit(self):
        return self.pool.submit(
            study, self.seed, workers=self.workers, trace=self.trace
        )

    def accept(self, result):
        self.results = result["runs"]
        self.summary = result["summary"]
        for row in self.results:
            failure = row["replay"]["difference"]
            if failure:
                self.error = f"Replay mismatch at {row['percent']}%, tick {failure['tick']}. Results withheld."
                return

    def click(self, event):
        if self.future is not None:
            return
        x, y = event.x, event.y
        if 16 <= y <= 52:
            if 706 <= x <= 841:
                self.seed += 1
                self.run()
            elif 854 <= x <= 1010:
                self.run()
            elif 584 <= x <= 694:
                self.seed = 42
                self.run()
            return
        if self.error or not 30 <= x <= 1010:
            return
        i = (y - ROW_TOP) // ROW_HEIGHT
        if i in (1, 2):
            self.selected = i
            self.draw()
        elif GROUP_TOP <= y < GROUP_TOP + 200:
            row = self.results[self.selected]
            group = (*GROUPS, "unfinished")[(y - GROUP_TOP) // 40]
            show_trips(
                self.root,
                row["report"],
                group,
                labels=("0%", f"{row['percent']}%"),
                decisions=row["decisions"],
            )

    def draw(self):
        self.view.delete("all")
        self.box(0, 0, 1040, 68, NAVY)
        for i, h in enumerate((17, 34, 24)):
            self.box(30 + 10 * i, 51 - h, 7, h, MINT)
        self.text(73, 33, "CitiesSpire", 23, PAPER, True)
        self.text(231, 34, "Guidance adoption", 17, MINT)
        for x, w, title in (
            (584, 110, "Seed 42"),
            (706, 135, "Next seed"),
            (854, 156, "Run again"),
        ):
            self.box(x, 16, w, 36, TEAL if x == 854 else "#264650")
            self.text(x + w / 2, 34, title, 14, PAPER, True, "center")
        if self.future or self.error:
            self.text(
                30,
                111,
                self.error or "Replaying 0%, 30% and 100% with identical demand…",
                18,
                RUST if self.error else TEAL,
                True,
            )
            return
        self.text(30, 103, headline(self.summary), 23, INK, True)
        self.text(
            1010,
            103,
            f"Seed {self.seed}   /   {self.results[0]['eligible']} eligible trips   /   {self.summary['matched_ticks']} ticks verified",
            14,
            TEAL,
            True,
            "e",
        )
        pattern = self.summary["pattern"]
        caution = (
            "The sign changes between tested levels. The exact threshold is unknown."
            if pattern == "sign_change"
            else "No sign reversal in the tested settings."
            if pattern != "unavailable"
            else "No savings estimate available."
        )
        self.text(
            30,
            136,
            f"Compared with 0% guidance on {self.summary['common_completed']} common completed trips. {caution}",
            14,
            MUTED,
        )
        for x, title in (
            (45, "Guidance"),
            (190, "Users"),
            (285, "Warned"),
            (387, "Diverted"),
            (552, "Freeway"),
            (691, "Surface"),
            (987, "Net ticks saved"),
        ):
            self.text(x, 171, title, 14, INK, True, "w" if x == 45 else "e")
        for x in (552, 691):
            self.text(x, 187, "peak  /  wait", 11, MUTED, False, "e")
        maximum = max(
            [abs(n) for n in self.summary["common_saved"] if n is not None] + [1]
        )
        for i, row in enumerate(self.results):
            y = ROW_TOP + i * ROW_HEIGHT
            active = i == self.selected
            self.box(30, y, 980, ROW_HEIGHT - 2, PALE if active else "#f0f2ed")
            if active:
                self.box(30, y, 5, ROW_HEIGHT - 2, TEAL)
            self.text(
                45,
                y + 20,
                f"{row['percent']}%" + ("   ›" if i else ""),
                16,
                TEAL if i else MUTED,
                True,
            )
            for x, key in ((190, "guided"), (285, "warned"), (387, "diverted")):
                self.text(x, y + 20, row[key], 16, INK, active, "e")
            for x, key in ((552, "freeway"), (691, "surface")):
                road = row["queues"][key]
                self.text(
                    x,
                    y + 20,
                    f"{road['peak']}   /   {road['wait']:.2f}",
                    15,
                    INK,
                    active,
                    "e",
                )
            saved = self.summary["common_saved"][i]
            color = TEAL if saved and saved > 0 else RUST if saved else MUTED
            self.box(808, y + 7, 1, 26, "#95aaa9")
            if saved:
                width = round(86 * saved / maximum)
                self.box(808 + min(0, width), y + 14, abs(width), 12, color)
            self.text(
                987,
                y + 20,
                "Baseline" if not i else "—" if saved is None else f"{saved:+.2f}",
                16,
                color,
                True,
                "e",
            )
        selected = self.results[self.selected]
        self.text(
            30,
            357,
            f"Who gained or lost time?    {selected['percent']}% vs 0%",
            18,
            INK,
            True,
        )
        self.text(
            1010,
            357,
            "Choose 30% or 100% above, then select a group to inspect trips.",
            13,
            TEAL,
            True,
            "e",
        )
        draw_groups(self, selected["report"], GROUP_TOP)
        self.box(30, 613, 980, 65, NAVY)
        self.text(
            45,
            633,
            "Same stock rule   ·   Report after tick 28   ·   Warning active for arrivals at ticks 29–36",
            14,
            MINT,
            True,
        )
        self.text(
            45,
            658,
            "Peak counts stopped vehicles. Wait is stopped vehicle-ticks. Positive savings mean shorter trips.",
            13,
            PAPER,
        )
        if self.trace.error:
            self.text(1010, 688, "Trace unavailable", 12, RUST, True, "e")


if __name__ == "__main__":
    args = arguments(__doc__)
    root = tk.Tk()
    AdoptionWindow(root, args.seed, args.workers)
    root.mainloop()
