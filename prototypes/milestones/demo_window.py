"""Optional workstation layout for the native demo windows."""

import json
import sys
import tkinter as tk
from pathlib import Path
from typing import Literal

type Anchor = Literal["nw", "n", "ne", "w", "center", "e", "sw", "s", "se"]

PREFERENCES = Path(__file__).resolve().parents[2] / ".private" / "demo-window.json"


def _bounds(screen: tuple[int, int]) -> tuple[int, int, int, int] | None:
    """Ignore malformed layouts and preferences saved for a different screen."""
    try:
        config = json.loads(PREFERENCES.read_text(encoding="utf-8-sig"))
    except OSError, ValueError, RecursionError:
        return None
    if not isinstance(config, dict) or config.get("screen") != list(screen):
        return None
    values: list[int] = []
    for key in ("x", "y", "width", "height"):
        value = config.get(key)
        if type(value) is not int:
            return None
        values.append(value)
    x, y, w, h = values
    if x < 0 or y < 0 or w < 640 or h < 480 or x + w > screen[0] or y + h > screen[1]:
        return None
    return x, y, w, h


def _frame() -> tuple[int, int, int]:
    """Invisible side inset, visible border and title height in Tk screen units."""
    from ctypes import windll

    metric = windll.user32.GetSystemMetrics
    # SM_CXSIZEFRAME + SM_CXPADDEDBORDER includes the invisible resize margin.
    frame = metric(32) + metric(92)
    border = metric(5)  # SM_CXBORDER
    return max(0, frame - border), border, frame + metric(4)  # SM_CYCAPTION


def _client_bounds(screen: tuple[int, int]) -> tuple[int, int, int, int] | None:
    bounds = _bounds(screen)
    if bounds is None:
        return None
    x, y, w, h = bounds
    inset, border, title = _frame()
    # Tk positions the outer window but sizes the client area.
    client_w = w - 2 * border - max(0, inset - x)
    return max(0, x - inset), y, client_w, h - title - border


def fit_demo(
    root: tk.Tk | tk.Toplevel,
    width: int,
    height: int,
    *,
    margin: tuple[int, int] = (36, 94),
    fixed: bool = False,
) -> float:
    """Scale a logical canvas once. Keep map clicks relative to the centered canvas."""
    screen = root.winfo_screenwidth(), root.winfo_screenheight()
    default = min(
        1.0, (screen[0] - margin[0]) / width, (screen[1] - margin[1]) / height
    )
    if sys.platform != "win32" or isinstance(root, tk.Toplevel):
        return default
    bounds = _client_bounds(screen)
    scale = default
    client_w, client_h = round(width * scale), round(height * scale)
    if bounds is not None:
        left, top, w, h = bounds
        fit = min(w / width, h / height)
        if fixed:
            # Raster maps and original dashboards only support repositioning.
            if fit >= 1:
                root.geometry(f"+{left}+{top}")
        elif fit >= 0.5:
            scale, client_w, client_h = fit, w, h
            root.configure(background="#102732")
            root.geometry(f"{w}x{h}+{left}+{top}")
    if not fixed and root.state() == "iconic":
        # On first taskbar restore Windows can clamp a non-resizable Tk window
        # to its unmapped 120 x 1 minimum, even with a correct restore rectangle.
        root.minsize(client_w, client_h)
    return scale
