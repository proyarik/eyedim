"""Pure popup label helpers (phase 4)."""

from __future__ import annotations

from typing import Any, Callable, Mapping


def target_name(target: str, monitors: Mapping[str, Mapping[str, Any]],
                translate: Callable[[str], str]) -> str:
    if target == "all":
        return translate("target_all")
    monitor = monitors.get(target) or {}
    return translate("target_mon").format(monitor.get("index", 0) + 1)


def target_subtitle(target: str, monitors: Mapping[str, Mapping[str, Any]],
                    translate: Callable[[str], str],
                    position_text: Callable[[Mapping[str, Any]], str]) -> str:
    if target == "all":
        return translate("target_all_sub")
    monitor = monitors.get(target) or {}
    name = monitor.get("name") or "Display"
    return f"{name} · {position_text(monitor)}"
