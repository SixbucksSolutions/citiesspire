"""The road editor and its magnifier use the same geometry and body positions."""

from math import hypot

from first_network import (
    BRIDGE,
    HALF_BOX,
    HUB,
    NAMES,
    REVERSE,
    SOUTH,
    TIPS,
    ZONE,
    arm,
    connection,
    offset,
    road,
)
from replay_demo import MINT, NAVY, PAPER, TEAL

GOLD = "#ffbd4a"
ASPHALT = "#304b59"
DASH = "#9cafb5"
RED = "#ff7658"
SEA = "#007b76"


class Roads:
    def __init__(self, canvas, scale, origin=(0, 64), zoom: float = 1):
        self.canvas = canvas
        self.scale = scale
        self.zoom = zoom
        self.s = scale * zoom
        self.origin = tuple(c * scale for c in origin)
        self.tag = "street"

    def coords(self, *xy):
        return [round(v * self.s + self.origin[i % 2]) for i, v in enumerate(xy)]

    def stroke(self, path, width, fill, **opts):
        self.canvas.create_line(
            *self.coords(*(v for point in path for v in point)),
            width=max(1, round(width * self.s)),
            fill=fill,
            tags=self.tag,
            joinstyle="round",
            **opts,
        )

    def box(self, x, y, r, b, color, **opts):
        self.canvas.create_rectangle(
            *self.coords(x, y, r, b), fill=color, tags=self.tag, **opts
        )

    def streets(self, plan):
        self.tag = "street"
        self.canvas.delete(self.tag)
        for key in TIPS:
            path = road(key, plan.hub if key in plan.arms else None)
            for width, color in ((38, "#a9b7a6"), (36, NAVY), (32, ASPHALT)):
                self.stroke(path, width, color)
            for n in (-8, 8):
                self.stroke(
                    offset(path, n),
                    0.65,
                    DASH,
                    dash=(max(2, round(6 * self.s)), max(3, round(7 * self.s))),
                )
            self.stroke(path, 1.4, "#ebcf84")
            if key in plan.routes or (
                key == BRIDGE and any(k in plan.routes for k in SOUTH)
            ):
                self.stroke(offset(path, 4), 6, "#246864")
            if "to_" + key in plan.routes or (
                key == BRIDGE and any(k in plan.routes for k in REVERSE)
            ):
                self.stroke(offset(path, -4), 6, "#355386")
        if not plan.hub:
            return
        x, y = plan.hub
        r = HALF_BOX
        self.box(x - r, y - r, x + r, y + r, ASPHALT, outline="#f2d592")
        for k in range(-48, 55, 12):
            self.stroke(
                (
                    (x + max(-r, k - r), y + min(r, k + r)),
                    (x + min(r, k + r), y + max(-r, k - r)),
                ),
                0.6,
                "#667166",
            )
        for key in SOUTH:
            if key in plan.routes:
                self.stroke(
                    connection(key, plan.hub),
                    2,
                    MINT,
                    arrow="last",
                    arrowshape=tuple(max(3, round(n * self.s)) for n in (7, 8, 3)),
                )
            if key in plan.arms:
                line = (
                    ((x, y + r + 1), (x + 16, y + r + 1))
                    if key == "us101"
                    else ((x - r - 1, y), (x - r - 1, y + 16))
                )
                self.stroke(line, 2.5, RED if key in plan.closed else PAPER)
        if plan.two_way:
            for key in REVERSE:
                if key in plan.routes:
                    self.stroke(
                        connection(key, plan.hub),
                        2,
                        "#9ecbff",
                        arrow="last",
                        arrowshape=tuple(max(3, round(n * self.s)) for n in (7, 8, 3)),
                    )
            if BRIDGE in plan.arms:
                self.stroke(
                    ((x - 16, y - r - 1), (x, y - r - 1)),
                    2.5,
                    PAPER if any(k in plan.routes for k in REVERSE) else RED,
                )

    def obstruction(self, exit_path, full):
        """Mark the affected lane in both views and point to it from off the pavement."""
        x, y = exit_path.at(12 if full else 22)
        color = "#bf351d" if full else "#925300"
        self.stroke(((x - 4, y), (x + 4, y)), 6, NAVY)
        self.stroke(((x - 4, y), (x + 4, y)), 4, RED if full else GOLD)
        self.stroke(((x - 4, y), (x + 4, y)), 3, PAPER, dash=(3, 3))
        cx, cy = self.coords(x, y)
        size = self.scale
        self.canvas.create_oval(
            cx - 10 * self.s,
            cy - 10 * self.s,
            cx + 10 * self.s,
            cy + 10 * self.s,
            outline=RED if full else GOLD,
            width=max(2, round(3 * size)),
            tags=self.tag,
        )
        tx = cx + round((76 if self.zoom == 1 else 70) * size)
        ty = cy + round((18 if self.zoom > 1 else -15) * size)
        self.canvas.create_line(
            tx,
            ty,
            cx + 9 * self.s,
            cy,
            fill=color,
            width=max(2, round(size * 4)),
            tags=self.tag,
        )
        self.canvas.create_rectangle(
            tx - 44 * size,
            ty - 13 * size,
            tx + 44 * size,
            ty + 13 * size,
            fill=color,
            outline=PAPER,
            tags=self.tag,
        )
        self.canvas.create_text(
            tx,
            ty,
            text="EXIT FULL" if full else "1 SPACE",
            fill=PAPER,
            font=("Segoe UI", -round(13 * size), "bold"),
            tags=self.tag,
        )

    def traffic(self, plan, frame, tracked=None):
        self.tag = "traffic"
        self.canvas.delete(self.tag)
        if frame["blocked"] or frame["one_space"]:
            for key in SOUTH:
                if key in plan.routes:
                    self.obstruction(plan.routes[key][-1], frame["blocked"])
                    break
        for car in frame["vehicles"]:
            key = car.get("route", car["origin"])
            rear = plan.point(key, car["rear"])
            front = plan.point(key, car["front"])
            dx, dy = front[0] - rear[0], front[1] - rear[1]
            distance = hypot(dx, dy)
            nx, ny = dx / distance, dy / distance

            def bar(a, b, width, color, rear=rear, nx=nx, ny=ny):
                self.stroke(
                    (
                        (rear[0] + a * nx, rear[1] + a * ny),
                        (rear[0] + b * nx, rear[1] + b * ny),
                    ),
                    width,
                    color,
                )

            if tracked == car["slot"]:
                x, y = (rear[0] + front[0]) / 2, (rear[1] + front[1]) / 2
                for width, color in ((5, NAVY), (3, "#ffeb59")):
                    self.canvas.create_oval(
                        *self.coords(x - 12, y - 12, x + 12, y + 12),
                        outline=color,
                        width=max(1, round(width * self.scale)),
                        tags=self.tag,
                    )
            if car["reserved"]:
                bar(-1, distance + 1, 8, MINT)
            bar(0, distance, 6.5, NAVY)
            bar(0.3, distance - 0.3, 5.4, GOLD if car["kind"] == "truck" else PAPER)
            bar(distance - 4, distance - 2, 4, "#598294")
            if car["speed"] == 0:
                bar(0, 1.8, 5.5, "#ff5a43")

    def markers(self, plan, selected):
        self.tag = "markers"
        self.canvas.delete(self.tag)
        for key, (x, y) in {
            "us101": (745, 672),
            "i280": (355, 641),
            BRIDGE: (829, 172),
        }.items():
            w = 56 if key == BRIDGE else 44
            self.box(x - w, y - 16, x + w, y + 16, NAVY, outline="")
            self.canvas.create_text(
                *self.coords(x, y - 1),
                text=NAMES[key],
                fill=PAPER,
                font=("Segoe UI", -round(15 * self.s), "bold"),
                tags=self.tag,
            )

        def pin(x, y, key):
            active = key == selected
            self.canvas.create_oval(
                *self.coords(x - 18, y - 18, x + 18, y + 18),
                fill=GOLD if active else MINT,
                outline=NAVY,
                width=2,
                tags=self.tag,
            )
            self.stroke(((x - 7, y), (x + 7, y)), 3, NAVY)
            if not active:
                self.stroke(((x, y - 7), (x, y + 7)), 3, NAVY)

        for key, point in TIPS.items():
            if key not in plan.arms:
                pin(*point, key)
        if plan.hub and len(plan.arms) == 1:
            x, y = plan.hub
            pin(x, y, HUB)
        elif plan.hub:
            x, y = plan.hub
            self.canvas.create_oval(
                *self.coords(x - 39, y - 39, x + 39, y + 39),
                outline=GOLD if selected == HUB else NAVY,
                width=2,
                dash=(5, 5),
                tags=self.tag,
            )

    def preview(self, plan, start, cursor):
        self.tag = "preview"
        self.canvas.delete(self.tag)
        if start is None:
            return
        if not plan.hub or start == HUB:
            self.box(*ZONE, "", outline=SEA, width=2, dash=(5, 4))
            a, b, c, d = ZONE
            for x in range(a + 8, c, 16):
                for y in range(b + 8, d, 16):
                    self.box(x - 1, y - 1, x + 1, y + 1, SEA, outline="")
        if cursor is None:
            return
        try:
            proposed = plan.draw(start, cursor)
        except ValueError:
            origin = plan.hub if start == HUB else TIPS[start]
            if origin != cursor:
                self.stroke((origin, cursor), 2, NAVY, dash=(4, 5))
            return
        for key in proposed.arms:
            if key not in plan.arms or proposed.hub != plan.hub:
                path = arm(key, proposed.hub)
                self.stroke(path, 12, TEAL)
                self.stroke(path, 4, MINT, dash=(6, 4))
        x, y = proposed.hub
        self.canvas.create_oval(
            *self.coords(x - 14, y - 14, x + 14, y + 14),
            outline=NAVY,
            fill=GOLD,
            tags=self.tag,
        )
