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


def port_chip_boxes(boxes, canvas_h: float, chip_h: float = 11.0,
                    gap: float = 2.0, inset: float = 2.0,
                    min_icon_h: float = 16.0):
    """Return one port badge rectangle under every monitor box.

    The badges are all-or-nothing: when the layout leaves no room under even
    one monitor (stacked or 3+ displays), an empty list is returned and the
    mini-map keeps its current look.  Input switching then stays available
    through the right-click menu.
    """
    chips = []
    for monitor, x0, y0, x1, y1 in boxes:
        if (y1 - y0) < min_icon_h:
            return []
        top = y1 + gap
        if top + chip_h > canvas_h - 1.0:
            return []
        chips.append((monitor, x0 + inset, top, x1 - inset, top + chip_h))
    return chips


def mini_map_target(boxes, chips, x: float, y: float):
    """Hit-test the mini-map: ``("chip"|"monitor", key)`` or ``None``.

    Port badges sit just below their monitor box and must win over the
    monitor hit box for clicks on their shared edge.
    """
    for monitor, x0, y0, x1, y1 in chips:
        if x0 <= x <= x1 and y0 <= y <= y1:
            return ("chip", monitor["key"])
    for monitor, x0, y0, x1, y1 in boxes:
        if x0 <= x <= x1 and y0 <= y <= y1:
            return ("monitor", monitor["key"])
    return None


def popup_position(pw: int, ph: int, icon, work_area, scale: float = 1.0):
    """Place the popup next to the tray icon or in the work-area corner.

    ``icon`` is ``(left, top, right, bottom)`` or None; ``work_area`` is
    ``(left, top, right, bottom)``.
    """
    wl, wt, wr, wb = work_area
    if icon:
        il, it, ir, ib = icon
        left_taskbar = ir <= wl
        right_taskbar = il >= wr
        if left_taskbar or right_taskbar:
            # Vertical taskbar: anchor to the bottom corner where the
            # clock/notification area lives.
            x = (wl + 8) if left_taskbar else (wr - pw - 8)
            y = wb - ph - 8
            x = max(wl + 6, min(wr - pw - 6, x))
            y = max(wt + 6, min(wb - ph - 6, y))
            return int(x), int(y)
        space_above = it - wt
        space_below = wb - ib
        if space_above >= ph + 8 and space_above >= space_below:
            y = it - ph - 8
        elif space_below >= ph + 8:
            y = ib + 8
        else:
            y = it - ph - 8 if space_above >= space_below else ib + 8
        gap_left = il - wl
        gap_right = wr - ir
        if gap_left < gap_right and gap_left < int(80 * scale):
            x = wl + 8
        else:
            x = wr - pw - 8
        x = max(wl + 6, min(wr - pw - 6, x))
        y = max(wt + 6, min(wb - ph - 6, y))
        return int(x), int(y)
    return (int(max(wl + 6, wr - pw - int(10 * scale))),
            int(max(wt + 6, wb - ph - int(60 * scale))))


def order_panel_rects(rects, cursor):
    """Put the monitor under the cursor first, preserving the rest."""
    ordered = []
    for rect in rects:
        left, top, right, bottom = rect
        under = (cursor is not None
                 and left <= cursor[0] < right and top <= cursor[1] < bottom)
        ordered.insert(0, rect) if under else ordered.append(rect)
    return ordered
