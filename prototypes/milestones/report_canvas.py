"""Scaled drawing and button hit-testing shared by the two lab reports."""

import tkinter as tk
from collections.abc import Callable

from demo_window import Anchor
from replay_demo import INK, MINT, NAVY, PAPER

SLATE = "#234251"
SOFT = "#deebe6"
TEAL = "#005850"


class ReportCanvas:
    view: tk.Canvas
    scale: float
    buttons: list[tuple[float, float, float, float, Callable[[], object]]]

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
