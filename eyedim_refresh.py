"""Pure monitor refresh planner.

Takes a snapshot of the current per-monitor settings plus a new enumeration
and returns the settings that should be applied. No Tk, no Win32, no
screen_brightness_control; the only injected side effect is
``read_brightness``.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Mapping, Sequence

from eyedim_core import valid_original_brightness
from eyedim_monitors import sbc_index


@dataclass(frozen=True)
class MonitorView:
    key: str
    values: tuple[int, int, int]
    dim: int
    original: int | None
    online: bool = True


@dataclass(frozen=True)
class RefreshInput:
    monitors: Mapping[str, MonitorView]
    target: str
    all_values: tuple[int, int, int]
    originals: Mapping[str, int | None] | None = None

    def original_map(self) -> Mapping[str, int | None]:
        if self.originals is None:
            return {key: view.original for key, view in self.monitors.items()}
        result = dict(self.originals)
        for key, view in self.monitors.items():
            result.setdefault(key, view.original)
        return result


@dataclass(frozen=True)
class RefreshedMonitor:
    key: str
    values: tuple[int, int, int]
    dim: int
    original: int | None
    online: bool = True


@dataclass(frozen=True)
class RefreshOutcome:
    monitors: dict[str, RefreshedMonitor]
    originals: dict[str, int | None]
    target: str
    added: tuple[str, ...]
    removed: tuple[str, ...]
    reloaded: tuple[str, ...]
    warnings: tuple[str, ...]
    changed: bool
    offline: tuple[str, ...] = ()
    returned: tuple[str, ...] = ()


def _triple(values: Sequence[Any],
            fallback: tuple[int, int, int]) -> tuple[int, int, int]:
    try:
        result = tuple(int(v) for v in values)
    except Exception:
        return fallback
    if len(result) != 3:
        return fallback
    return (max(0, min(100, result[0])),
            max(0, min(100, result[1])),
            max(0, min(100, result[2])))


def _clamp_int(value: Any, default: int = 0) -> int:
    try:
        return max(0, min(100, int(value)))
    except Exception:
        return default


def _unchanged(state: RefreshInput,
               warnings: list[str]) -> RefreshOutcome:
    originals = dict(state.original_map())
    monitors = {
        key: RefreshedMonitor(
            key=key, values=view.values, dim=view.dim,
            original=originals.get(key, view.original),
            online=view.online)
        for key, view in state.monitors.items()
    }
    return RefreshOutcome(
        monitors=monitors,
        originals=originals,
        target=state.target,
        added=(),
        removed=(),
        reloaded=(),
        warnings=tuple(warnings),
        changed=False,
        offline=tuple(key for key, view in state.monitors.items()
                      if not view.online),
    )


def plan_refresh(state: RefreshInput,
                 new_monitors: Sequence[Mapping[str, Any]],
                 read_brightness: Callable[[int], int | None],
                 complete: bool = True) -> RefreshOutcome:
    """Plan a monitor refresh without mutating application state.

    ``complete=False`` (partial enumeration or fallback) keeps the current
    state when there is something to keep; this avoids losing settings on a
    transient enumeration failure.
    """
    new_monitors = list(new_monitors or [])
    if not new_monitors:
        if complete and state.monitors:
            offline = tuple(key for key, view in state.monitors.items()
                            if view.online)
            monitors = {
                key: RefreshedMonitor(
                    key=key, values=view.values, dim=view.dim,
                    original=view.original, online=False)
                for key, view in state.monitors.items()
            }
            target = "all"
            return RefreshOutcome(
                monitors=monitors,
                originals=dict(state.original_map()),
                target=target,
                added=(),
                removed=(),
                reloaded=(),
                warnings=(),
                changed=bool(offline or state.target != "all"),
                offline=offline,
            )
        return _unchanged(state, ["refresh: empty monitor enumeration"])
    if not complete and state.monitors:
        return _unchanged(
            state,
            ["refresh: incomplete monitor enumeration; keeping current state"])

    warnings: list[str] = []
    old_originals = dict(state.original_map())
    originals = dict(old_originals)
    all_values = _triple(state.all_values, (80, 10, 50))
    monitors: dict[str, RefreshedMonitor] = {}
    added: list[str] = []
    reloaded: list[str] = []
    returned: list[str] = []
    seen: set[str] = set()

    for entry in new_monitors:
        if not isinstance(entry, Mapping):
            warnings.append(
                "refresh: non-mapping monitor entry was skipped")
            continue
        key = str(entry.get("key") or "")
        if not key:
            warnings.append("refresh: monitor without a key was skipped")
            continue
        if key in seen:
            warnings.append(f"refresh: duplicate monitor key {key!r}")
            continue
        seen.add(key)

        old = state.monitors.get(key)
        values = old.values if old is not None else all_values
        dim = old.dim if old is not None else 0
        if old is None:
            added.append(key)
        elif not old.online:
            returned.append(key)

        stored = old_originals.get(key, None)
        need_read = key not in old_originals or stored is None
        original = stored
        if need_read:
            idx = sbc_index(entry)
            if idx is None:
                original = None
            else:
                try:
                    raw = read_brightness(idx)
                except Exception as exc:
                    warnings.append(
                        f"refresh: brightness read failed for {key!r} "
                        f"idx={idx}: {exc!r}")
                    raw = None
                    original = None
                else:
                    original = valid_original_brightness(raw)
                    if raw is not None and original is None:
                        warnings.append(
                            f"refresh: invalid original brightness {raw!r} "
                            f"for {key!r}")
                reloaded.append(key)
            originals[key] = original

        monitors[key] = RefreshedMonitor(
            key=key,
            values=tuple(values),
            dim=_clamp_int(dim, 0),
            original=original,
            online=True,
        )

    if not monitors and state.monitors:
        warnings.append(
            "refresh: no valid monitors in enumeration; keeping current state")
        return _unchanged(state, warnings)

    # Known monitors that disappeared from the enumeration stay in the model
    # as offline; their values/dims/originals are preserved.
    offline: list[str] = []
    for key, view in state.monitors.items():
        if key in seen:
            continue
        if view.online:
            offline.append(key)
        monitors[key] = RefreshedMonitor(
            key=key,
            values=view.values,
            dim=view.dim,
            original=old_originals.get(key, view.original),
            online=False,
        )

    new_keys = {key for key, monitor in monitors.items() if monitor.online}
    removed: tuple[str, ...] = ()
    target = state.target
    if target != "all" and target not in new_keys:
        target = "all"
        warnings.append(
            f"refresh: target {state.target!r} disappeared; selecting 'all'")

    changed = bool(added or offline or returned or reloaded
                   or target != state.target)
    return RefreshOutcome(
        monitors=monitors,
        originals=originals,
        target=target,
        added=tuple(added),
        removed=removed,
        reloaded=tuple(reloaded),
        warnings=tuple(warnings),
        changed=changed,
        offline=tuple(offline),
        returned=tuple(returned),
    )
