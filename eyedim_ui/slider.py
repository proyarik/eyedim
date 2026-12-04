"""Pure slider geometry (phase 4)."""

from __future__ import annotations


def slider_thumb_x(value: float, from_: float, to: float,
                   width: float, margin: float) -> float:
    inner = width - 2 * margin
    if to > from_ and inner > 0:
        return margin + inner * (value - from_) / (to - from_)
    return margin


def slider_value_from_x(x: float, from_: float, to: float,
                        width: float, margin: float) -> float:
    inner = width - 2 * margin
    if inner <= 0:
        return from_
    x = max(margin, min(width - margin, x))
    fraction = (x - margin) / inner
    return from_ + fraction * (to - from_)


def slider_wheel_value(value: float, delta: int, from_: float, to: float,
                       step: float = 3) -> float:
    return max(from_, min(to, value + delta * step))


def slider_has_usable_width(width: float, margin: float) -> bool:
    return width - 2 * margin > 0


def resolve_accent(accent):
    return accent() if callable(accent) else accent
