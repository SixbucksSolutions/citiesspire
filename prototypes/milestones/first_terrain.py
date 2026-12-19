"""Original, fixed peninsula terrain. No imagery, street data or asset dependencies.

The stylized coast follows the demo's geographic extent; the analytic relief is
an original illustration, not surveyed elevation. All coordinates are logical.
"""

import tkinter as tk
from functools import lru_cache
from math import exp, sin

WIDTH, HEIGHT = 960, 768
_COAST = (
    (298, 85),
    (317, 94),
    (338, 108),
    (383, 110),
    (426, 100),
    (471, 99),
    (510, 91),
    (547, 91),
    (574, 93),
    (608, 104),
    (632, 121),
    (657, 149),
    (672, 177),
    (693, 207),
    (700, 237),
    (695, 266),
    (708, 283),
    (700, 300),
    (709, 321),
    (709, 346),
    (724, 369),
    (728, 405),
    (748, 410),
    (747, 432),
    (770, 449),
    (786, 476),
    (763, 488),
    (780, 509),
    (811, 526),
    (830, 543),
    (812, 562),
    (825, 581),
    (807, 594),
    (820, 611),
    (801, 630),
    (774, 638),
    (756, 654),
    (732, 640),
    (706, 655),
    (682, 647),
    (673, 681),
    (677, 724),
    (687, 768),
    (227, 768),
    (215, 719),
    (204, 667),
    (192, 615),
    (179, 557),
    (170, 501),
    (163, 444),
    (155, 390),
    (147, 335),
    (143, 286),
    (137, 264),
    (148, 245),
    (172, 224),
    (193, 218),
    (220, 221),
    (248, 212),
    (264, 193),
    (276, 163),
    (286, 125),
)
_MARIN = (
    (42, 0),
    (235, 0),
    (218, 20),
    (195, 36),
    (166, 24),
    (136, 17),
    (102, 20),
    (79, 34),
    (64, 24),
)
_ISLAND = (
    (739, 0),
    (781, 0),
    (791, 26),
    (815, 48),
    (804, 74),
    (786, 91),
    (767, 84),
    (759, 57),
)
_HILLS = (
    (415, 399, 30, 43, 0.76),
    (428, 431, 29, 37, 0.64),
    (391, 468, 36, 46, 0.60),
    (454, 499, 35, 33, 0.53),
    (464, 696, 66, 55, 0.98),
    (389, 573, 36, 62, 0.38),
    (353, 166, 42, 35, 0.47),
    (205, 244, 40, 24, 0.32),
    (573, 182, 28, 33, 0.29),
    (580, 296, 27, 24, 0.27),
    (641, 390, 25, 28, 0.38),
    (599, 474, 37, 25, 0.43),
    (744, 553, 36, 26, 0.36),
    (570, 592, 32, 35, 0.37),
    (161, 0, 65, 28, 0.65),
)


def _inside(x, y, polygon):
    inside = False
    previous = polygon[-1]
    for current in polygon:
        ax, ay = previous
        bx, by = current
        if (ay > y) != (by > y) and x < (bx - ax) * (y - ay) / (by - ay) + ax:
            inside = not inside
        previous = current
    return inside


def is_land(x, y):
    """Whether a logical map point belongs to the editable peninsula."""
    return 0 <= x < WIDTH and 0 <= y < HEIGHT and _inside(x, y, _COAST)


@lru_cache(maxsize=1)
def _fields():
    """Half-resolution smooth relief and a chamfer shoreline distance field."""
    w, h = WIDTH // 2, HEIGHT // 2
    mask = bytearray(w * h)
    elevations = [0.0] * (w * h)
    polygons = (_COAST, _MARIN, _ISLAND)
    xs = [
        [exp(-(((2 * x - cx) / sx) ** 2) / 2) * a for x in range(w)]
        for cx, cy, sx, sy, a in _HILLS
    ]
    for y in range(h):
        yy = y * 2
        weights = [exp(-(((yy - cy) / sy) ** 2) / 2) for cx, cy, sx, sy, a in _HILLS]
        # Scan conversion keeps point-in-polygon work outside the pixel loop.
        for polygon in polygons:
            crossings = []
            ax, ay = polygon[-1]
            for bx, by in polygon:
                if (ay > yy) != (by > yy):
                    crossings.append(ax + (bx - ax) * (yy - ay) / (by - ay))
                ax, ay = bx, by
            crossings.sort()
            for left, right in zip(crossings[::2], crossings[1::2], strict=True):
                for x in range(max(0, int(left / 2) + 1), min(w, int(right / 2) + 1)):
                    i = y * w + x
                    mask[i] = 1
                    elevations[i] = sum(
                        row[x] * a for row, a in zip(xs, weights, strict=True)
                    )
    distance = [999.0] * (w * h)
    for y in range(1, h - 1):
        for x in range(1, w - 1):
            i = y * w + x
            if mask[i] != mask[i - 1] or mask[i] != mask[i - w]:
                distance[i] = 0.0
    for y in range(1, h):
        for x in range(1, w):
            i = y * w + x
            distance[i] = min(
                distance[i],
                distance[i - 1] + 1,
                distance[i - w] + 1,
                distance[i - w - 1] + 1.414,
            )
    for y in range(h - 2, -1, -1):
        for x in range(w - 2, -1, -1):
            i = y * w + x
            distance[i] = min(
                distance[i],
                distance[i + 1] + 1,
                distance[i + w] + 1,
                distance[i + w + 1] + 1.414,
            )
    return mask, elevations, distance


@lru_cache(maxsize=5)
def _ppm(scale, viewport=None):
    left, top, width, height = viewport or (
        0,
        0,
        round(WIDTH * scale),
        round(HEIGHT * scale),
    )
    mask, elevation, distance = _fields()
    w, h = WIDTH // 2, HEIGHT // 2
    pixels = bytearray(width * height * 3)
    for y in range(height):
        fy = min(h - 1.001, (top + y / scale) / 2)
        iy, ty = int(fy), fy % 1
        for x in range(width):
            fx = min(w - 1.001, (left + x / scale) / 2)
            ix, tx = int(fx), fx % 1
            i = iy * w + ix
            d = distance[i] * 2
            if mask[i]:
                z = (elevation[i] * (1 - tx) + elevation[i + 1] * tx) * (1 - ty) + (
                    elevation[i + w] * (1 - tx) + elevation[i + w + 1] * tx
                ) * ty
                dx = elevation[i + 1] - elevation[max(0, i - 1)]
                dy = elevation[i + w] - elevation[max(0, i - w)]
                shade = max(-30, min(30, (-dx - dy) * 240))
                z = min(1.3, z)
                grain = sin(fx * 1.3 + sin(fy * 0.8)) * 0.7
                contour = 2.7 if z > 0.16 and (z * 22) % 1 < 0.045 else 0
                beach = max(0, 1 - d / 7) * 10
                rgb = (
                    222 - z * 65 + shade + grain + beach - contour,
                    225 - z * 38 + shade + grain + beach - contour,
                    194 - z * 63 + shade + grain + beach - contour,
                )
            else:
                shallows = exp(-d / 17)
                line = 2 if d < 65 and (d / 15) % 1 < 0.055 else 0
                rgb = (
                    43 + shallows * 75 + line,
                    104 + shallows * 66 + line,
                    128 + shallows * 40 + line,
                )
            offset = (y * width + x) * 3
            pixels[offset : offset + 3] = bytes(max(0, min(255, round(c))) for c in rgb)
    return f"P6\n{width} {height}\n255\n".encode() + pixels


def relief(canvas, scale, viewport=None):
    return tk.PhotoImage(master=canvas, data=_ppm(scale, viewport), format="PPM")


def draw_terrain(canvas, scale, top):
    """Draw terrain and restrained geography labels; retain the returned image."""
    image = relief(canvas, scale)
    canvas.create_image(0, top * scale, anchor="nw", image=image, tags="terrain")

    def label(x, y, text, size, color, **kwargs):
        canvas.create_text(
            x * scale,
            (y + top) * scale,
            text=text,
            font=("Georgia", max(8, round(size * scale))),
            fill=color,
            tags="terrain",
            **kwargs,
        )

    label(505, 171, "S A N  F R A N C I S C O", 17, "#3d574b")
    label(72, 330, "Pacific\nOcean", 19, "#c4dee2")
    label(851, 346, "San Francisco\nBay", 19, "#c4dee2")
    label(352, 405, "Twin Peaks", 11, "#395b47", anchor="e")
    label(380, 55, "G O L D E N  G A T E", 10, "#c4dee2")
    label(908, 39, "N\n↑", 14, "#c4dee2")
    return image
