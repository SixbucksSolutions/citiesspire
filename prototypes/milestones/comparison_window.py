"""Shared navigation for two recorded runs with checkpoint and disk verification."""

import subprocess
import tkinter as tk
from abc import ABC, abstractmethod

from demo_window import fit_demo
from playtest_watch import start_for_window
from replay_demo import MINT, NAVY, PAPER
from report_canvas import ReportCanvas

W, H = 1320, 874
WASH = "#eef3ee"
GOLD = "#ffda86"


class ComparisonWindow(ReportCanvas, ABC):
    def __init__(self, root, title, study, playback, directory):
        self.root = root
        self.title = title
        root.title(f"CitiesSpire  ·  {title}")
        self.scale = fit_demo(root, W, H)
        root.resizable(False, False)
        self.view = tk.Canvas(
            root, width=self.px(W), height=self.px(H), bg=PAPER, highlightthickness=0
        )
        self.view.pack(expand=True)
        self.buttons = []
        self.timer = None
        self.study = study
        self.p = playback(self.study, directory)
        self.p.speed = 2
        self.proof: dict | None = None
        self.reader = start_for_window(self.p.trace, window=self)
        self.view.bind("<Button-1>", self.click)
        self.view.bind(
            "<Motion>",
            lambda e: self.view.configure(cursor="hand2" if self.target(e) else ""),
        )
        root.protocol("WM_DELETE_WINDOW", self.close)
        root.bind("<space>", lambda _: self.play())
        root.bind("<Left>", lambda _: self.seek(self.p.step - 1))
        root.bind("<Right>", lambda _: self.seek(self.p.step + 1))
        self.draw()

    def cancel(self):
        if self.timer is not None:
            self.root.after_cancel(self.timer)
            self.timer = None

    def close(self):
        self.cancel()
        self.p.close()
        self.reader.set()
        self.root.destroy()

    def seek(self, step):
        self.cancel()
        self.p.seek(step)
        self.draw()

    def set_speed(self, n):
        self.p.speed = n
        self.draw()

    def play(self):
        self.cancel()
        if self.p.complete:
            self.proof = None
        self.p.play()
        self.refresh()

    def advance(self):
        self.timer = None
        self.p.advance()
        self.refresh()

    def refresh(self):
        self.draw()
        if self.p.running:
            self.timer = self.root.after(28, self.advance)

    def check(self):
        self.cancel()
        self.p.running = False
        trace = self.p.trace
        try:
            if trace.turn_error or not trace.turn_path:
                raise OSError("Recording unavailable")
            self.proof = self.study.verify(trace.turn_path)
        except OSError, subprocess.SubprocessError, ValueError, RuntimeError:
            self.proof = {
                "passed": False,
                "matched": 0,
                "total": self.study.end + 1,
                "unavailable": True,
            }
        self.p.verified(self.proof)
        self.draw()

    @abstractmethod
    def draw(self): ...

    def position_label(self):
        return f"Step {self.p.step}   /   {self.p.end}"

    def header(self):
        p = self.p
        self.box(0, 0, W, 64, NAVY)
        for i, h in enumerate((17, 33, 25)):
            self.box(22 + i * 10, 48 - h, 7, h, MINT)
        self.text(62, 31, "CitiesSpire", 22, PAPER, True)
        self.text(207, 31, self.title, 18, MINT)
        self.text(
            354,
            32,
            "Complete" if p.complete else "Running" if p.running else "Paused",
            16,
            GOLD,
            True,
        )
        self.text(465, 32, self.position_label(), 16, PAPER)
        label = "Replay" if p.complete else "Pause" if p.running else "Play"
        self.button(683, 14, 117, label, self.play, dark=True, active=True)
        for i, n in enumerate((1, 2, 4)):
            self.button(
                816 + i * 78,
                14,
                67,
                f"{n}×",
                lambda n=n: self.set_speed(n),
                active=p.speed == n,
                dark=True,
            )
        self.button(
            1096, 14, 200, "Check replay", self.check, dark=True, active=p.complete
        )
        self.box(0, 64, W, 68, WASH)
