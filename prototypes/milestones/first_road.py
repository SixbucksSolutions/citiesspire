"""Draw a road on the bare peninsula, then inspect two approaches to the bridge."""

import argparse
import json
import tkinter as tk
from math import dist

from demo_window import Anchor, fit_demo
from first_flow import OPEN_TICK, RELEASE_TICK, STEPS, TICKS
from first_network import HUB, NAMES, SOUTH, Plan, example
from first_study import Experiment, report, study
from first_terrain import draw_terrain
from first_view import GOLD, Roads
from playtest_watch import start_for_window
from regional_panel import access_panel, comparison_panel, follow_panel
from replay_demo import INK, LINE, MINT, MUTED, NAVY, PAPER, RUST, TEAL

WIDTH, HEIGHT = 1320, 832
SIDE = 960
HEADER = 64
ZOOM = 1.95


class RoadWindow:
    def __init__(self, root, seed=42, *, two_way=False):
        self.root = root
        root.title(
            "CitiesSpire  ·  Two-way traffic"
            if two_way
            else "CitiesSpire  ·  First road"
        )
        root.resizable(False, False)
        fit = fit_demo(root, WIDTH, HEIGHT, margin=(36, 98), fixed=True)
        self.scale = next((s for s in (1, 0.875, 0.75, 0.625) if s <= fit), 0.5)
        self.view = tk.Canvas(
            root,
            width=self.px(WIDTH),
            height=self.px(HEIGHT),
            highlightthickness=0,
            bg=PAPER,
        )
        self.view.pack()
        self.terrain = draw_terrain(self.view, self.scale, HEADER)
        self.map = Roads(self.view, self.scale)
        self.detail = tk.Canvas(
            self.view,
            highlightthickness=0,
            bg="#506c63",
            width=self.px(280),
            height=self.px(238),
        )
        self.zoom = None
        self.run = Experiment(seed, two_way=two_way)
        self.reader = start_for_window(self.run.trace, window=self)
        self.selected = None
        self.error = None
        self.drag = None
        self.timer = None
        self.speed = 2
        self.lane_editor = None
        self.view.bind("<ButtonPress-1>", self.press)
        self.view.bind("<ButtonRelease-1>", self.release)
        self.view.bind("<Motion>", self.hover)
        self.view.bind("<Button-3>", lambda _: self.cancel())
        root.bind("<Escape>", lambda _: self.cancel())
        root.bind("<space>", lambda _: self.play())
        root.bind("<Right>", lambda _: self.skip(STEPS))
        root.bind("<Control-z>", lambda _: self.undo())
        for key, n in enumerate((1, 2, 4), 1):
            root.bind(str(key), lambda _, n=n: self.change_speed(n))
        root.protocol("WM_DELETE_WINDOW", self.close)
        self.redraw()

    def px(self, n):
        return round(n * self.scale)

    def rect(self, x, y, w, h, fill, outline=""):
        self.view.create_rectangle(
            self.px(x),
            self.px(y),
            self.px(x + w),
            self.px(y + h),
            fill=fill,
            outline=outline,
            tags="hud",
        )

    def text(
        self,
        x,
        y,
        label,
        size=15,
        color=INK,
        bold=False,
        anchor: Anchor = "w",
    ):
        self.view.create_text(
            self.px(x),
            self.px(y),
            text=label,
            fill=color,
            anchor=anchor,
            font=("Segoe UI", -self.px(size), "bold" if bold else "normal"),
            tags="hud",
        )

    def button(self, x, y, w, label, action, active=False):
        self.rect(x, y, w, 36, MINT if active else "#21404c" if action else "#e3ebe7")
        self.text(
            x + w / 2,
            y + 17,
            label,
            15,
            NAVY if active else PAPER if action else MUTED,
            True,
            "center",
        )
        if action:
            self.buttons.append((x, y, w, 36, action))

    def press(self, event):
        x, y = event.x / self.scale, event.y / self.scale
        self.drag = None
        for a, b, w, h, command in self.buttons:
            if a <= x < a + w and b <= y < b + h:
                command()
                return
        if (
            x >= SIDE
            or y < HEADER
            or (self.run.plan.two_way and 20 <= x <= 288 and 88 <= y <= 294)
        ):
            return
        if self.run.running:
            self.error = "Pause to edit the road network."
            self.paint()
            return
        point = (x, y - HEADER)
        if self.selected:
            self.commit(point)
            return
        snap = self.run.plan.snap(point)
        if not snap or snap in self.run.plan.arms:
            self.error = "Select a + marker or the junction."
        else:
            self.drag = point
            self.error = None
            self.selected = snap
            self.map.preview(self.run.plan, snap, None)
            self.map.markers(self.run.plan, snap)
        self.paint()

    def release(self, event):
        point = event.x / self.scale, event.y / self.scale - HEADER
        if self.drag and self.selected and dist(self.drag, point) > 12:
            self.commit(point)
        self.drag = None

    def hover(self, event):
        if self.selected:
            x, y = event.x / self.scale, event.y / self.scale - HEADER
            self.map.preview(
                self.run.plan,
                self.selected,
                (x, y) if 0 <= x < SIDE and y >= 0 else None,
            )
            self.view.tag_raise("hud")

    def commit(self, point):
        try:
            updated = self.run.plan.draw(self.selected, point)
        except ValueError as error:
            self.error = str(error)
            self.paint()
            return
        self.edit(updated, "draw")

    def reset_selection(self):
        self.selected = self.error = self.drag = None
        self.map.preview(self.run.plan, None, None)

    def cancel(self):
        self.reset_selection()
        self.map.markers(self.run.plan, None)
        self.paint()

    def edit(self, plan, action, blocked=None):
        self.reset_selection()
        self.run.edit(plan, action, blocked=blocked)
        self.redraw()

    def undo(self):
        if not self.run.running:
            self.reset_selection()
            self.run.undo()
            self.redraw()

    def follow(self, direction, kind):
        self.run.follow(direction, kind)
        self.paint()

    def restart(self):
        self.run.restart()
        self.cancel()
        self.schedule()

    def play(self):
        if not self.run.plan.routes:
            self.error = "Connect a southern road to the bridge first."
            self.paint()
            return
        self.reset_selection()
        self.map.markers(self.run.plan, None)
        self.run.toggle()
        self.paint()
        self.schedule()

    def schedule(self):
        if self.timer is not None:
            self.root.after_cancel(self.timer)
            self.timer = None
        if self.run.running:
            self.timer = self.root.after(round(1000 / (STEPS * self.speed)), self.pulse)

    def change_speed(self, n):
        self.speed = n
        self.schedule()
        self.paint()

    def pulse(self):
        self.timer = None
        self.run.advance(1)
        self.paint()
        self.schedule()

    def skip(self, count=None):
        if not self.run.plan.routes:
            return
        self.reset_selection()
        self.map.markers(self.run.plan, None)
        self.run.running = False
        self.run.advance(count)
        self.paint()
        self.schedule()

    def close(self):
        if self.lane_editor and self.lane_editor.root.winfo_exists():
            self.lane_editor.close()
        self.run.finish("window_close")
        self.schedule()
        self.reader.set()
        self.root.destroy()

    def edit_lanes(self):
        """Open an independent rules comparison on the paused map layout."""
        from lane_demo import LaneWindow

        if self.lane_editor and self.lane_editor.root.winfo_exists():
            self.lane_editor.root.lift()
            return
        self.cancel()
        self.lane_editor = LaneWindow(
            tk.Toplevel(self.root), self.run.seed, self.run.plan
        )

    def redraw(self):
        plan = self.run.plan
        self.map.streets(plan)
        self.map.markers(plan, self.selected)
        self.zoom = None
        self.detail.place_forget()
        if plan.hub:
            self.detail.place(x=self.px(24), y=self.px(526))
            x, y = plan.hub
            self.zoom = Roads(
                self.detail, self.scale, (140 - x * ZOOM, 119 - y * ZOOM), ZOOM
            )
            self.zoom.streets(plan)
        self.paint()

    def guidance(self):
        p = self.run
        if self.error:
            return self.error, "Esc cancels a drawing."
        if self.selected:
            if self.selected == HUB:
                return (
                    "Move or extend the junction.",
                    "Click inside the grid or snap to a +.",
                )
            if p.plan.hub:
                return "Snap to the junction.", "Click the center of the marked box."
            return (
                f"Drawing from {NAMES[self.selected]}",
                "Click a + or place a junction in the grid.",
            )
        if not p.plan.hub:
            return (
                "Build a route to enable Play.",
                "Click two + markers or choose Example.",
            )
        if not p.plan.routes:
            if p.plan.closed:
                return (
                    "No route. Play is unavailable.",
                    "Reopen a direction or choose Example.",
                )
            return (
                "These stubs have no route to the bay.",
                "Connect the remaining + to the junction.",
            )
        if p.complete:
            return (
                "Run complete. Try a different rule.",
                f"Edits restart the same {p.frame['requested']} trips.",
            )
        if p.step == 0 and len(p.plan.arms) < 3:
            return (
                "Play, or connect the remaining stub.",
                "Select its + and click the junction.",
            )
        if p.step == 0:
            return (
                "Press Play, then choose a trip."
                if p.plan.two_way
                else "Press Play to follow the traffic.",
                "Click the junction to move it.",
            )
        bridge_bound = any(key in p.plan.routes for key in SOUTH)
        if p.frame["blocked"] and bridge_bound:
            return (
                f"Bridge exit full until tick {RELEASE_TICK}.",
                "Bridge-bound vehicles must wait.",
            )
        if p.frame["one_space"] and bridge_bound:
            return f"One space until tick {OPEN_TICK}.", "Only one driver can claim it."
        if p.step in p.holds:
            owner = next((v for v in p.frame["vehicles"] if v["reserved"]), None)
            if owner and owner["kind"] == "car" and p.plan.two_way:
                return (
                    f"Car #{owner['slot']} is coming off the bridge.",
                    "Its rear must clear before the next trip.",
                )
            return (
                "The truck still occupies the box.",
                "Lane 2 is free. Late guidance was denied.",
            )
        return (
            "Both views follow the same vehicles.",
            "Pause to change the junction rules.",
        )

    def paint(self):
        p = self.run
        plan = p.plan
        frame = p.frame
        self.buttons = []
        self.view.delete("hud")
        self.map.traffic(plan, frame, p.tracked)
        if self.zoom:
            self.zoom.traffic(plan, frame, p.tracked)
            self.rect(20, 480, 288, 328, NAVY)
            self.text(35, 503, "Junction", 17, PAPER, True)
            status = (
                "Exit full"
                if frame["blocked"]
                else "One space"
                if frame["one_space"]
                else "Open"
            )
            if not any(k in plan.routes for k in SOUTH):
                status = "Return only" if plan.routes else "No route"
            elif plan.two_way and status != "Open":
                status = "Bridge · " + status
            self.text(290, 503, status, 15, GOLD, True, "e")
            slot = frame["owner"]
            message = "Box clear" if slot is None else f"#{slot} holds lane 1"
            self.text(35, 785, message, 14, MINT, True)
            self.text(290, 785, "Lane 2 free", 14, PAPER, False, "e")
        self.rect(0, 0, WIDTH, HEADER, NAVY)
        for i, h in enumerate((17, 34, 24)):
            self.rect(26 + 10 * i, 49 - h, 7, h, MINT)
        self.text(68, 32, "CitiesSpire", 23, PAPER, True)
        self.text(219, 32, "San Francisco", 17, PAPER)
        self.text(
            398,
            32,
            "Complete" if p.complete else "Playing" if p.running else "Paused",
            16,
            GOLD,
            True,
        )
        self.text(506, 32, f"Tick {p.step / STEPS:.1f} / {TICKS}", 16, PAPER)
        ready = bool(plan.routes)
        self.button(
            666,
            14,
            102,
            "Pause"
            if p.running
            else "Replay"
            if p.complete
            else "Play"
            if ready
            else "No route",
            self.play if ready else None,
            ready,
        )
        for i, n in enumerate((1, 2, 4)):
            self.button(
                780 + i * 54,
                14,
                48,
                f"{n}×",
                lambda n=n: self.change_speed(n),
                n == self.speed,
            )
        self.button(
            960,
            14,
            112,
            "Next stop",
            (lambda: self.skip(TICKS * STEPS)) if ready and not p.complete else None,
        )
        self.button(
            1082, 14, 98, "Finish", self.skip if ready and not p.complete else None
        )
        self.button(1190, 14, 106, "Restart", self.restart)
        self.rect(0, 61, WIDTH * p.step / (TICKS * STEPS), 3, MINT)
        if plan.two_way:
            follow_panel(self)
            self.button(
                20,
                304,
                268,
                "Open lane controls"
                if len(plan.arms) == 3
                else "Link all roads to edit lanes",
                self.edit_lanes if len(plan.arms) == 3 and not p.running else None,
            )
        self.sidebar()

    def sidebar(self):
        p = self.run
        plan = p.plan
        frame = p.frame
        can_edit = not p.running
        self.rect(SIDE, HEADER, WIDTH - SIDE, HEIGHT - HEADER, PAPER)
        self.text(
            984, 101, "Two-way traffic" if plan.two_way else "First road", 26, INK, True
        )
        self.text(1295, 105, f"Seed {p.seed}", 14, MUTED, anchor="e")
        title, hint = self.guidance()
        self.text(984, 139, title, 15, RUST if self.error else TEAL, True)
        self.text(984, 162, hint, 14, MUTED)
        self.button(
            984,
            188,
            121,
            "Example",
            (lambda: self.edit(example(plan.two_way), "example")) if can_edit else None,
            can_edit and not plan.routes,
        )
        self.button(
            1113, 188, 83, "Undo", self.undo if can_edit and p.history else None
        )
        self.button(
            1204,
            188,
            92,
            "Clear",
            (lambda: self.edit(Plan(two_way=plan.two_way), "clear"))
            if can_edit and plan.arms
            else None,
        )
        if plan.two_way:
            access_panel(self)
            comparison_panel(self)
            return
        self.text(984, 260, "Junction rules", 19, INK, True)
        self.text(1295, 261, f"{len(plan.routes)} / 2 routes", 14, MUTED, anchor="e")
        for i, (key, label) in enumerate(
            (("us101", "US-101   ↑   Straight"), ("i280", "I-280   ↱   Turn north"))
        ):
            top = 284 + 60 * i
            ready = plan.connected(key)
            legal = key in plan.routes
            self.rect(984, top, 312, 53, "#e3f3eb" if legal else "#f1f1ea", LINE)
            self.text(996, top + 16, label, 15, INK, True)
            self.text(
                996,
                top + 37,
                "Lane 1 to bridge lane 1" if ready else "Needs road to bridge",
                13,
                MUTED,
            )
            self.text(
                1283,
                top + 25,
                "Allow" if ready and not legal else "Ban" if ready else "Unlinked",
                14,
                TEAL if ready else MUTED,
                True,
                "e",
            )
            if ready and can_edit:
                self.buttons.append(
                    (
                        984,
                        top,
                        312,
                        53,
                        lambda key=key: self.edit(plan.toggle(key), "rule"),
                    )
                )
        self.text(984, 425, "Edits replay the same demand from tick 0.", 14, MUTED)
        self.button(
            984,
            451,
            156,
            "Test full exit",
            (lambda: self.edit(plan, "exit", True)) if can_edit else None,
            p.blocked,
        )
        self.button(
            1148,
            451,
            148,
            "Always open",
            (lambda: self.edit(plan, "exit", False)) if can_edit else None,
            not p.blocked,
        )
        self.rect(984, 507, 312, 1, LINE)
        self.text(984, 539, "Regional trips", 20, INK, True)
        self.text(1296, 540, f"{frame['requested']} requested", 14, MUTED, anchor="e")
        self.text(984, 578, "Same tick", 14, MUTED)
        self.text(1207, 578, "Before", 14, MUTED, True, "e")
        self.text(1295, 578, "Now", 14, TEAL, True, "e")
        for i, (label, key) in enumerate(
            (
                ("Finished", "completed"),
                ("Unfinished", "unfinished"),
                ("No route", "unserved"),
                ("Queued", "queued"),
                ("Stopped time", "waiting"),
                ("Lane changes denied", "locked"),
            )
        ):
            y = 607 + i * 29
            self.text(984, y, label, 15)
            for x, stats in ((1207, p.before), (1295, frame)):
                value = (
                    "—"
                    if stats is None
                    else f"{stats[key]:.1f}"
                    if key == "waiting"
                    else str(stats[key])
                )
                self.text(x, y, value, 16, MUTED if x == 1207 else TEAL, True, "e")
        self.rect(984, 775, 312, 1, LINE)
        self.text(
            984,
            800,
            f"Across    {frame['cars']} cars    ·    {frame['trucks']} trucks",
            15,
            INK,
            True,
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument(
        "--two-way",
        action="store_true",
        help="Run regional cars and freight in both directions",
    )
    parser.add_argument(
        "--batch",
        action="store_true",
        help="Compare a bare map, the example and a banned turn in JSON",
    )
    args = parser.parse_args()
    if args.batch:
        built = example(args.two_way)
        result = {"seed": args.seed, "ticks": TICKS}
        layouts = [
            ("bare", Plan(two_way=args.two_way)),
            ("built", built),
            ("no_i280", built.toggle("i280")),
        ]
        if args.two_way:
            layouts.append(("no_return_i280", built.toggle("to_i280")))
        for name, plan in layouts:
            result[name] = report(study(args.seed, plan, not args.two_way)[-1])
        print(json.dumps(result))
        return
    root = tk.Tk()
    RoadWindow(root, args.seed, two_way=args.two_way)
    root.mainloop()


if __name__ == "__main__":
    main()
