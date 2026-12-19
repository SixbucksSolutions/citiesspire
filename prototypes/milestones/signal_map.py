"""Original schematic renderer for the two-junction signal experiment.

Only committed frame distances drive vehicle positions. The geometry is a
normalized diagram, not the regional map or an additional simulation.
"""

import tkinter as tk

from lane_controls import Rules, change_path, endpoints

PAPER = "#fcfbf6"
NAVY = "#102732"
TEAL = "#007a70"
MINT = "#84e4c0"
MUTED = "#506970"
RUST = "#b84022"
ROAD = "#284650"
GOLD = "#efbd60"
CYAN = "#62e5f5"
HUB = (616, 424)


class SignalMap:
    """A child Canvas; callers may pack/grid ``canvas`` or use ``widget``."""

    def __init__(self, canvas, scale):
        self.scale = scale
        self.canvas = tk.Canvas(
            canvas,
            width=900 * scale,
            height=372 * scale,
            bg=PAPER,
            highlightthickness=0,
        )
        self.widget = self.canvas
        self.rules = Rules()

    def _line(self, *coords, **kw):
        for key in ("width", "arrowshape"):
            if key in kw:
                value = kw[key]
                kw[key] = (
                    tuple(x * self.scale for x in value)
                    if isinstance(value, tuple)
                    else value * self.scale
                )
        if "dash" in kw:
            kw["dash"] = tuple(max(1, round(v * self.scale)) for v in kw["dash"])
        return self.canvas.create_line(*(v * self.scale for v in coords), **kw)

    def _text(self, x, y, text, color=MUTED, size=11, **kw):
        self.canvas.create_text(
            x * self.scale,
            y * self.scale,
            text=text,
            fill=color,
            font=("Segoe UI", -max(8, round(size * self.scale))),
            **kw,
        )

    @staticmethod
    def _arms(index):
        if index == 0:
            return {"us101": (-1, 0, 215), "i280": (0, -1, 118), "bridge": (1, 0, 160)}
        return {"bridge": (-1, 0, 175), "i280": (0, 1, 115), "us101": (1, 0, 200)}

    def _point(self, index, arm, lane, incoming, fraction):
        cx, cy = ((265, 190), (650, 190))[index]
        dx, dy, extent = self._arms(index)[arm]
        # Right-hand traffic: the incoming carriageway lies to the left of
        # the outward vector; two lanes have independent center lines.
        offset = (8 + 16 * (lane - 1)) * (-1 if incoming else 1)
        radius = 34 + (extent - 34) * fraction
        return cx + dx * radius - dy * offset, cy + dy * radius + dx * offset

    def _vehicle_point(self, index, vehicle, distance):
        route = vehicle["route"]
        origin, destination = endpoints(route)
        lane = vehicle.get("in_lane", vehicle.get("lane", 1))
        out = vehicle.get("out_lane") or self.rules.exit_lane(route, lane) or lane
        entry, box, departure = self.rules.paths(route, lane, HUB)
        approach = entry.length
        if "change_from" in vehicle:
            approach = change_path(HUB, vehicle["change_from"], lane).length
        if distance <= approach:
            display_lane = lane
            if "change_from" in vehicle:
                # Match the source path's quintic lane-change window.
                source = change_path(
                    HUB, vehicle["change_from"], vehicle["change_from"]
                )
                u = min(1, max(0, (distance - (source.length - 100)) / 55))
                weight = u**3 * (10 - 15 * u + 6 * u * u)
                display_lane = vehicle["change_from"] + weight * (
                    lane - vehicle["change_from"]
                )
            return self._point(
                index,
                origin,
                display_lane,
                True,
                min(1, max(0, 1 - distance / approach)),
            )
        if distance >= approach + box.length:
            return self._point(
                index,
                destination,
                out,
                False,
                min(1, (distance - approach - box.length) / departure.length),
            )
        t = (distance - approach) / box.length
        a = self._point(index, origin, lane, True, 0)
        d = self._point(index, destination, out, False, 0)
        ix, iy, _ = self._arms(index)[origin]
        ox, oy, _ = self._arms(index)[destination]
        b = (a[0] - ix * 24, a[1] - iy * 24)
        c = (d[0] - ox * 24, d[1] - oy * 24)
        return tuple(
            (1 - t) ** 3 * a[k]
            + 3 * (1 - t) ** 2 * t * b[k]
            + 3 * (1 - t) * t * t * c[k]
            + t**3 * d[k]
            for k in (0, 1)
        )

    def _roads(self, index, greens, frame):
        cx, cy = ((265, 190), (650, 190))[index]
        for arm, (dx, dy, extent) in self._arms(index).items():
            ex, ey = cx + dx * extent, cy + dy * extent
            self._line(cx, cy, ex, ey, fill=ROAD, width=66, capstyle="butt")
            self._line(
                cx + dx * 36, cy + dy * 36, ex, ey, fill="#a1b7ad", width=1, dash=(6, 7)
            )
            for side in (-1, 1):
                self._line(
                    cx + dx * 36 - dy * 16 * side,
                    cy + dy * 36 + dx * 16 * side,
                    ex - dy * 16 * side,
                    ey + dx * 16 * side,
                    fill="#718b8e",
                    width=1,
                    dash=(4, 7),
                )
            a = self._point(index, arm, 1, True, 0)
            b = self._point(index, arm, 2, True, 0)
            self._line(
                a[0] - dy * 7,
                a[1] + dx * 7,
                b[0] + dy * 7,
                b[1] - dx * 7,
                fill=PAPER,
                width=2,
            )
            go = arm in greens
            owner_other = any(
                car.get("reserved")
                and car.get("origin", endpoints(car["route"])[0]) != arm
                for car in frame.get("vehicles", ())
            )
            state = (
                "CONFLICT"
                if go and len(greens) > 1
                else "YIELD"
                if go and owner_other
                else "GO"
                if go
                else "WAIT"
            )
            color = {
                "YIELD": GOLD,
                "GO": MINT,
                "WAIT": "#ffac95",
                "CONFLICT": "#ff795e",
            }[state]
            # Signal tags sit beyond the curb, clear of bodies and stop lines.
            tx = cx + dx * 79 + dy * 67
            ty = cy + dy * 79 - dx * 49
            self._text(tx, ty, state, color=TEAL if state == "GO" else RUST, size=10)
            self._line(
                a[0] + dx * 7,
                a[1] + dy * 7,
                b[0] + dx * 7,
                b[1] + dy * 7,
                fill=color,
                width=3,
            )
            p = self._point(index, arm, 1, False, 0.63)
            self._line(
                p[0] - dx * 7,
                p[1] - dy * 7,
                p[0] + dx * 7,
                p[1] + dy * 7,
                fill="#c8d8d1",
                width=1,
                arrow="last",
                arrowshape=(5, 6, 2),
            )
        self._text(cx, cy, "A" if index == 0 else "B", MINT, 16)

    def _halo(self, x, y):
        # Keep the selected car visible even where a long arm is compressed.
        ring = [
            (x + dx, y + dy)
            for dx, dy in (
                (-9, 0),
                (-6, -7),
                (0, -9),
                (6, -7),
                (9, 0),
                (6, 7),
                (0, 9),
                (-6, 7),
                (-9, 0),
            )
        ]
        self._line(*(v for point in ring for v in point), fill=CYAN, width=1.6)

    def draw(self, junctions, greens, link, focus=None):
        """Render two lane_flow frames and the one-way committed handoff queue."""
        self.canvas.delete("all")
        self._text(24, 22, "SIGNAL CORRIDOR", NAVY, 13, anchor="w")
        self._text(
            876,
            22,
            "White car   ·   Gold truck   ·   Cyan selected",
            size=10,
            anchor="e",
        )
        self._text(61, 137, "US 101 · West", NAVY, anchor="w")
        self._text(265, 49, "I-280 · North", NAVY)
        self._text(863, 137, "US 101 · East", NAVY, anchor="e")
        self._text(650, 331, "I-280 · South", NAVY)
        self._text(448, 135, "Bridge → Link", TEAL)
        self._line(425, 190, 475, 190, fill="#dce8df", width=66)
        self._line(432, 205, 468, 205, fill=TEAL, width=2, arrow="last")
        selected = None
        for index in range(2):
            frame = junctions[index] or {}
            self._roads(index, tuple(greens[index]), frame)
            for vehicle in frame.get("vehicles", ()):
                front = self._vehicle_point(index, vehicle, vehicle["front"])
                rear = self._vehicle_point(index, vehicle, vehicle["rear"])
                color = (
                    CYAN
                    if vehicle.get("id") == focus
                    else (GOLD if vehicle.get("kind") == "truck" else PAPER)
                )
                if vehicle.get("id") == focus:
                    selected = ((rear[0] + front[0]) / 2, (rear[1] + front[1]) / 2)
                self._line(*rear, *front, fill=color, width=5, capstyle="butt")
        # A queue is discrete transfer state, never interpolated fake motion.
        for i, vehicle in enumerate(link[:6]):
            x = 433 + (i % 3) * 14
            y = 208 - (i // 3) * 10
            color = (
                CYAN
                if vehicle.get("id") == focus
                else (GOLD if vehicle.get("kind") == "truck" else TEAL)
            )
            self._line(x, y, x + 9, y, fill=color, width=5)
            if vehicle.get("id") == focus:
                selected = (x + 4.5, y)
        if selected:
            self._halo(*selected)
        self._text(450, 246, f"Handoff · {len(link)}", TEAL, 10)
        self._text(
            24,
            355,
            "A → B transfers only · Positions follow committed bumper distances",
            size=10,
            anchor="w",
        )
        status = " / ".join(
            f"{name}  {'clearance' if not allowed else 'conflict preview' if len(allowed) > 1 else 'green'}"
            for name, allowed in zip(("A", "B"), greens, strict=True)
        )
        self._text(876, 355, status, NAVY, 10, anchor="e")
