"""Pure popup/mini-map layout helpers (phase 4).

Tk rendering stays in the application; these functions only compute text and
rectangle coordinates.
"""

from __future__ import annotations

from typing import Any, Callable, Mapping, Sequence


def monitor_position_text(monitor: Mapping[str, Any],
                          monitors: Sequence[Mapping[str, Any]],
                          translate: Callable[[str], str]) -> str:
    if not monitors:
        return ""
    rects = [m["rect"] for m in monitors]
    minx = min(r[0] for r in rects)
    maxx = max(r[2] for r in rects)
    miny = min(r[1] for r in rects)
    maxy = max(r[3] for r in rects)
    cx = (monitor["rect"][0] + monitor["rect"][2]) / 2.0
    cy = (monitor["rect"][1] + monitor["rect"][3]) / 2.0
    if (maxx - minx) > (maxy - miny):
        return translate("pos_left" if cx < (minx + maxx) / 2.0
                         else "pos_right")
    return translate("pos_top" if cy < (miny + maxy) / 2.0
                     else "pos_bottom")


def mini_map_boxes(monitors: Sequence[Mapping[str, Any]],
                   cw: float, ch: float):
    if not monitors:
        return []
    if len(monitors) > 2:
        pad = 2.0
        gap = 4.0
        cols = 2
        rows = (len(monitors) + 1) // 2
        cell_w = max(1.0, (cw - 2 * pad - (cols - 1) * gap) / cols)
        cell_h = max(1.0, (ch - 2 * pad - (rows - 1) * gap) / rows)
        out = []
        for i, monitor in enumerate(monitors):
            row = i // cols
            col = i % cols
            if len(monitors) % 2 == 1 and i == len(monitors) - 1:
                x = (cw - cell_w) / 2.0
            else:
                x = pad + col * (cell_w + gap)
            y = pad + row * (cell_h + gap)
            out.append((monitor, x, y, x + cell_w, y + cell_h))
        return out
    minx = min(m["rect"][0] for m in monitors)
    miny = min(m["rect"][1] for m in monitors)
    maxx = max(m["rect"][2] for m in monitors)
    maxy = max(m["rect"][3] for m in monitors)
    spanx = max(1, maxx - minx)
    spany = max(1, maxy - miny)
    pad = 2.0
    scale = min((cw - 2 * pad) / spanx, (ch - 2 * pad) / spany)
    offx = (cw - spanx * scale) / 2.0
    offy = (ch - spany * scale) / 2.0
    out = []
    for monitor in monitors:
        left, top, right, bottom = monitor["rect"]
        out.append((
            monitor,
            offx + (left - minx) * scale,
            offy + (top - miny) * scale,
            offx + (right - minx) * scale,
            offy + (bottom - miny) * scale,
        ))
    return out


def box_key_at(boxes, x: float, y: float):
    for monitor, x0, y0, x1, y1 in boxes:
        if x0 <= x <= x1 and y0 <= y <= y1:
            return monitor["key"]
    return None
