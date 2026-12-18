"""Compare the cost and traffic effects of a faster municipal closure report."""

import tkinter as tk

from connected import REQUEST_TICK
from connected_study import arguments, study
from policy_demo import GROUPS, PALE, draw_groups, show_trips
from replay_demo import INK, MINT, MUTED, NAVY, PAPER, RUST, TEAL, ExperimentWindow
from signal_view import SignalReplay

GROUP_TOP = 332
GUIDANCE = (0, 30, 100)
FREQUENCIES = (1, 4, 12)


def headline(net):
    if net is None:
        return "No completed pairs to compare"
    if net == 0:
        return "No net change in travel time"
    effect = "saved" if net > 0 else "added"
    return f"City feed {effect} {abs(net):.2f} travel ticks"


def price_label(price):
    return "No net savings" if price is None else f"{price:,.2f} credits per tick saved"


class ConnectedWindow(ExperimentWindow):
    def __init__(
        self, root, seed=42, percent=30, workers=4, incidents=4, actuated=False
    ):
        self.actuated = actuated
        self.lab = actuated
        self.replay = SignalReplay(self)
        self.percent = percent
        self.workers = workers
        self.incidents = incidents
        super().__init__(root, seed, "Connected Roads", 718)

    def run(self):
        self.replay.pause()
        super().run()

    def close(self):
        self.replay.pause()
        super().close()

    def submit(self):
        return self.pool.submit(
            study,
            self.seed,
            percent=self.percent,
            workers=self.workers,
            incidents=self.incidents,
            actuated=self.actuated,
            trace=self.trace,
        )

    def accept(self, result):
        self.results = result
        self.summary = result["summary"]
        if self.actuated and result["report"] is not None:
            self.replay.reset()
        if result["report"] is None:
            failure = (
                result["crowd"]["replay"]["difference"]
                or result["city"]["replay"]["difference"]
            )
            self.error = f"Replay differed at tick {failure['tick']}. Benefits and price withheld."

    def click(self, event):
        if self.future is not None:
            return
        x, y = event.x, event.y
        if 16 <= y <= 52:
            self.replay.pause()
            for i, level in enumerate(GUIDANCE):
                if 513 + 64 * i <= x <= 570 + 64 * i:
                    self.percent = level
                    self.run()
                    return
            if 720 <= x <= 846:
                if self.actuated and not self.lab:
                    self.actuated = False
                else:
                    self.seed += 1
                self.run()
            elif 858 <= x <= 1010:
                if self.error:
                    self.actuated = self.lab = False
                    self.run()
                    return
                self.lab = not self.lab
                if not self.actuated:
                    self.actuated = True
                    self.run()
                else:
                    self.draw()
        elif self.lab and not self.error:
            self.replay.click(x, y)
        elif not self.error and GROUP_TOP <= y < GROUP_TOP + 200 and 30 <= x <= 1010:
            group = (*GROUPS, "unfinished")[(y - GROUP_TOP) // 40]
            show_trips(
                self.root, self.results["report"], group, labels=("Crowd", "City")
            )
        elif not self.error and 642 <= y <= 674:
            for i, n in enumerate(FREQUENCIES):
                if 404 + 55 * i <= x <= 451 + 55 * i:
                    self.incidents = n
                    self.run()
                    return

    def draw(self):
        self.view.delete("all")
        self.box(0, 0, 1040, 68, NAVY)
        for i, h in enumerate((17, 34, 24)):
            self.box(30 + i * 10, 51 - h, 7, h, MINT)
        self.text(73, 33, "CitiesSpire", 23, PAPER, True)
        self.text(223, 34, "Connected Roads", 17, MINT)
        self.text(498, 34, "Guidance", 14, PAPER, False, "e")
        for i, n in enumerate(GUIDANCE):
            x = 513 + 64 * i
            active = n == self.percent
            self.box(x, 16, 57, 36, MINT if active else "#264650")
            self.text(x + 28, 34, f"{n}%", 14, INK if active else PAPER, True, "center")
        self.box(720, 16, 126, 36, "#264650")
        self.text(
            783,
            34,
            "Original" if self.actuated and not self.lab else "Next seed",
            14,
            PAPER,
            True,
            "center",
        )
        self.box(858, 16, 152, 36, TEAL)
        self.text(
            934,
            34,
            "Running…" if self.future else "Signal costs" if self.lab else "Signal lab",
            14,
            PAPER,
            True,
            "center",
        )
        if self.future or self.error:
            self.text(
                30,
                110,
                self.error or "Replaying the same closure with both feeds…",
                18,
                RUST if self.error else TEAL,
                True,
            )
            return
        if self.lab:
            self.replay.draw()
            return
        s = self.summary
        self.text(
            30,
            101,
            headline(s["net_ticks"]),
            23,
            TEAL if (s["net_ticks"] or 0) >= 0 else RUST,
            True,
        )
        users = self.results["crowd"]["guided"]
        self.text(
            1010,
            101,
            f"{'Actuated   /   ' if self.actuated else ''}Seed {self.seed}   /   {users} guidance users   /   {s['matched_ticks']} ticks verified",
            14,
            INK,
            True,
            "e",
        )
        self.text(
            30,
            132,
            f"Report delay starts at the tick {REQUEST_TICK} closure request. Road columns show peak stopped vehicles and waiting time in vehicle-ticks.",
            14,
            MUTED,
        )
        for x, title in (
            (46, "Source"),
            (277, "Report tick"),
            (399, "Delay"),
            (510, "Warned"),
            (627, "Diverted"),
            (805, "Freeway"),
            (992, "Surface road"),
        ):
            self.text(x, 164, title, 14, INK, True, "w" if x == 46 else "e")
        for i, (key, name) in enumerate(
            (("crowd", "Crowdsourced"), ("city", "City feed"))
        ):
            row = self.results[key]
            y = 182 + 40 * i
            self.box(30, y, 980, 38, PALE if i else "#f0f2ed")
            self.text(46, y + 19, name, 15, TEAL if i else INK, True)
            for x, field in (
                (277, "report_tick"),
                (399, "delay"),
                (510, "warned"),
                (627, "diverted"),
            ):
                self.text(x, y + 19, row[field], 15, INK, True, "e")
            for x, road in ((805, "freeway"), (992, "surface")):
                q = row["queues"][road]
                self.text(
                    x, y + 19, f"{q['peak']}   /   {q['wait']:.2f}", 15, INK, True, "e"
                )
        self.text(30, 287, "Who gained or lost time with the city feed?", 18, INK, True)
        self.text(
            1010, 287, "Select a group to inspect individual trips", 13, TEAL, True, "e"
        )
        draw_groups(self, self.results["report"], GROUP_TOP)
        self.draw_costs()
        if self.trace.error:
            self.text(1010, 514, "Trace unavailable", 13, RUST, True, "e")

    def draw_costs(self):
        bill = self.results["budget"]
        a = bill["assumptions"]
        self.box(30, 540, 980, 162, NAVY)
        self.text(46, 562, "ILLUSTRATIVE CITY COSTS   /   GAME CREDITS", 13, MINT, True)
        self.text(
            993, 562, f"Upfront total   {bill['capital']:,}", 16, PAPER, True, "e"
        )
        for x, label, amount in (
            (
                46,
                f"New sensors   {a['new_segments']} × {a['sensor_price']:,}",
                bill["new_sensors"],
            ),
            (
                372,
                f"Retrofits   {a['existing_segments']} × {a['retrofit_price']:,}",
                bill["retrofits"],
            ),
            (705, "Operations center", a["center"]),
        ):
            self.text(x, 590, label, 14, PAPER)
            self.text(x + 284, 590, f"{amount:,}", 15, PAPER, True, "e")
        self.text(
            46,
            617,
            f"Upfront cost spread over {a['months']} months   +   {a['monthly_it']:,} IT each month   =   {bill['monthly']:,.0f} credits per month",
            14,
            MINT,
        )
        self.text(46, 658, "Comparable incidents per month", 15, PAPER, True)
        for i, n in enumerate(FREQUENCIES):
            x = 404 + 55 * i
            active = n == self.incidents
            self.box(x, 642, 47, 32, MINT if active else "#315461")
            self.text(x + 23, 658, n, 14, INK if active else PAPER, True, "center")
        price = bill["credits_per_tick"]
        self.text(
            992,
            658,
            price_label(price),
            18,
            MINT if price is not None else "#ffbe88",
            True,
            "e",
        )
        self.text(
            46,
            687,
            "The monthly projection assumes each incident repeats this measured change in total travel time.",
            12,
            "#c0d7d6",
        )


if __name__ == "__main__":
    args = arguments(__doc__)
    root = tk.Tk()
    ConnectedWindow(root, **vars(args))
    root.mainloop()
