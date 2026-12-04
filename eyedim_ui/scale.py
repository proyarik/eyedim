"""UI scaling helper (phase 4)."""

from __future__ import annotations


def ui_scale(root) -> float:
    try:
        return max(1.0, root.winfo_fpixels("1i") / 96.0)
    except Exception:
        return 1.0
