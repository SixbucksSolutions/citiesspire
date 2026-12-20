"""Inspect native input reports without advancing the simulation clock."""

import argparse
import tkinter as tk

from demo_window import fit_demo
from intake_playback import Playback
from playtest_watch import start_for_window
from replay_demo import INK, MINT, NAVY, PAPER
from report_canvas import SOFT, TEAL, ReportCanvas

W, H = 1320, 874
LABELS = {
    "queue": "Queue",
    "merge": "Merge",
    "lane_choice": "Lane choice",
    "diversion": "Diversion",
}


class IntakeWindow(ReportCanvas):
    def __init__(self, root, *, study=None, directory=None):
        self.root = root
        root.title("CitiesSpire  ·  Input lab")
        self.scale = fit_demo(root, W, H)
        root.resizable(False, False)
        self.view = tk.Canvas(
            root, width=self.px(W), height=self.px(H), bg=PAPER, highlightthickness=0
        )
        self.view.pack(expand=True)
        self.buttons = []
        if study is None:
            from intake_study import Study

            study = Study()
        self.study = study
        self.reports = {case: self.study.inspect(case) for case in LABELS}
        self.p = Playback(directory)
        self.page = 0
        self.checked = False
        self.rejected = None
        self.reader = start_for_window(self.p.trace, window=self)
        self.view.bind("<Button-1>", self.click)
        self.view.bind(
            "<Motion>",
            lambda e: self.view.configure(cursor="hand2" if self.target(e) else ""),
        )
        root.protocol("WM_DELETE_WINDOW", self.close)
        self.present("queue")

    def close(self):
        self.p.close()
        self.reader.set()
        self.root.destroy()

    def present(self, case, proof="inspect"):
        if case != self.p.case or proof in ("inspect", "restore"):
            self.page = 0
            self.checked = False
            self.rejected = None
        if proof == "check":
            self.checked = True
        if proof == "bad":
            self.rejected = self.study.reject(case)
        data = dict(self.reports[case], page=self.page)
        if self.rejected is not None:
            data["rejected"] = self.rejected
        self.p.show(case, proof, data)
        self.draw()

    def turn_page(self, delta):
        pages = max(1, (len(self.reports[self.p.case]["requests"]) + 3) // 4)
        self.page = max(0, min(pages - 1, self.page + delta))
        self.present(self.p.case, "page")

    def draw(self):
        self.view.delete("all")
        self.buttons.clear()
        report = self.reports[self.p.case]
        initial = report["initial"]
        self.box(0, 0, W, 66, NAVY)
        for i, height in enumerate((17, 33, 25)):
            self.box(22 + i * 10, 48 - height, 7, height, MINT)
        self.text(62, 33, "CitiesSpire", 22, PAPER, True)
        self.text(213, 33, "Input lab", 18, MINT)
        self.text(1288, 33, "RUST CLI  /  STATIC REPORT", 15, PAPER, True, "e")
        self.text(28, 108, "Before the first vehicle moves", 30, INK, True)
        self.text(
            28,
            145,
            "Portable files → native loader → ordered requests + opening world",
            17,
        )
        for i, (case, label) in enumerate(LABELS.items()):
            self.button(
                28 + i * 150,
                178,
                138,
                label,
                lambda c=case: self.present(c),
                active=case == self.p.case,
            )
        for i, (label, proof) in enumerate(
            (("Check IDs", "check"), ("Bad input", "bad"), ("Restore", "restore"))
        ):
            self.button(
                800 + i * 164,
                178,
                150,
                label,
                lambda p=proof: self.present(self.p.case, p),
                dark=True,
            )
        self.box(28, 239, 740, 533, SOFT)
        self.text(48, 270, "Ordered creation requests", 23, INK, True)
        self.text(48, 302, "Full stable IDs · creation time · input order", 15)
        requests = report["requests"]
        for i, request in enumerate(requests[self.page * 4 : self.page * 4 + 4]):
            y = 344 + i * 88
            self.text(
                48,
                y,
                f"Slot {request['slot']}   /   {request['kind']}   /   tick {request['created_tick']} · substep {request['created_substep']}",
                16,
                "#004b45",
                True,
            )
            self.text(48, y + 27, request["id"], 14)
            location = request.get("origin", request.get("lane", "—"))
            self.text(48, y + 51, f"Origin / lane  {location}", 14)
        self.button(48, 722, 178, "Previous requests", lambda: self.turn_page(-1))
        self.button(242, 722, 154, "Next requests", lambda: self.turn_page(1))
        pages = max(1, (len(requests) + 3) // 4)
        self.text(
            736,
            740,
            f"Page {self.page + 1} / {pages} · {len(requests)} requests",
            15,
            INK,
            False,
            "e",
        )
        self.box(792, 239, 500, 285, NAVY)
        self.text(814, 270, "Initial state", 23, MINT, True)
        self.text(
            814,
            308,
            f"Tick {initial['tick']} · substep {initial['substep']} · seed {report['seed']}",
            16,
            PAPER,
        )
        self.text(
            814,
            344,
            f"Active {len(initial['active'])}   /   Waiting {len(initial['waiting'])}   /   Completed {len(initial['completed'])}",
            16,
            PAPER,
        )
        self.text(814, 381, "No vehicles admitted yet", 20, MINT, True)
        self.text(
            814,
            418,
            f"Due slots  {', '.join(map(str, initial['due_slots'])) or 'none'}",
            15,
            PAPER,
        )
        self.text(
            814, 450, f"Built  {', '.join(initial['built']) or 'none'}", 15, PAPER
        )
        self.text(
            814,
            485,
            f"{len(initial['segments'])} directed segments · {len(initial['roads'])} road IDs",
            15,
            PAPER,
        )
        self.box(792, 544, 500, 228, SOFT)
        self.text(814, 576, "Independent reference check", 22, INK, True)
        if self.checked:
            self.text(
                814,
                616,
                f"IDs  {report['matched']} / {report['total']} matched",
                20,
                INK,
                True,
            )
            state = "MATCH" if report["state_matched"] else "MISMATCH"
            result = "PASS" if report["passed"] else "FAIL"
            self.text(
                814, 649, f"Initial state  {state}   /   All report bytes  {result}", 16
            )
        else:
            self.text(814, 617, "Check IDs reveals the comparison scores.", 16)
            self.text(814, 647, "Includes initial state and every ordered request.", 15)
        if self.rejected is not None:
            label = "REJECTED" if self.rejected else "NOT REJECTED"
            self.text(814, 695, f"Private copy with invalid ID  {label}", 16, INK, True)
        else:
            self.text(814, 695, "Bad input tests one altered ID in a private copy.", 15)
        self.text(814, 740, "Restore resets this report view.", 15)
        self.text(28, 810, "Input loaded · clock unchanged", 15, TEAL, True)
        self.text(
            28,
            840,
            "No committed turns. Admission, driving and routing are not simulated here.",
            17,
        )
        self.text(
            1288,
            810,
            "Rust CLI loads files independently of Python",
            15,
            INK,
            False,
            "e",
        )
        self.text(
            1288, 840, f"Native report  {report['bytes']:,} bytes", 15, INK, False, "e"
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--minimized", action="store_true")
    args = parser.parse_args()
    root = tk.Tk()
    if args.minimized:
        root.iconify()
    IntakeWindow(root)
    root.mainloop()


if __name__ == "__main__":
    main()
