"""Application state model and config (de)serialization (phase 2).

Pure Python: no Tk, Win32 or hardware access. The app still keeps its
module-level globals during the migration; this module is the tested target
model they will be replaced with.
"""

from __future__ import annotations

from collections.abc import Mapping, MutableMapping
from dataclasses import dataclass, field
from typing import Any, Mapping, Sequence

from eyedim_core import valid_input_code, valid_original_brightness

DEFAULT_VALUES: tuple[int, int, int] = (80, 10, 50)
Rect = tuple[int, int, int, int]


def _triple(values: Any,
            fallback: tuple[int, int, int] = DEFAULT_VALUES
            ) -> list[int]:
    if not isinstance(values, (list, tuple)) or len(values) != 3:
        return list(fallback)
    out = []
    for value, default in zip(values, fallback):
        try:
            out.append(max(0, min(100, int(value))))
        except Exception:
            out.append(default)
    return out


def _clamp(value: Any, default: int = 0) -> int:
    try:
        return max(0, min(100, int(value)))
    except Exception:
        return default


def bootstrap_original_brightness(current: int | None,
                                  saved_original: int | None,
                                  saved_last_applied: int | None,
                                  clean_start: bool,
                                  first_run: bool) -> int | None:
    """Replicate the startup original-brightness heuristic."""
    if first_run or clean_start:
        return valid_original_brightness(current)
    if current is None:
        return valid_original_brightness(saved_original)
    if saved_last_applied is not None and current == saved_last_applied:
        return valid_original_brightness(saved_original)
    return valid_original_brightness(current)


def bootstrap_last_applied(current: int | None,
                           saved_last_applied: int | None) -> int | None:
    if isinstance(current, int):
        return current
    return valid_original_brightness(saved_last_applied)


@dataclass
class MonitorState:
    key: str
    iface: str = ""
    device: str = ""
    name: str = ""
    rect: Rect = (0, 0, 0, 0)
    hmon: int | None = None
    primary: bool = False
    sbc_index: int | None = None
    sbc_method: str | None = None
    values: list[int] = field(default_factory=lambda: list(DEFAULT_VALUES))
    dim: int = 0
    original_brightness: int | None = None
    last_applied_brightness: int | None = None
    input_source: int | None = None
    online: bool = True
    order: int = 0

    @classmethod
    def from_entry(cls, entry: Mapping[str, Any], *,
                   values: Sequence[int], dim: int = 0,
                   original: int | None = None,
                   last_applied: int | None = None,
                   input_source: int | None = None,
                   order: int = 0, online: bool = True) -> "MonitorState":
        entry = entry if isinstance(entry, Mapping) else {}
        raw_idx = entry.get("sbc_index")
        sbc_idx = (raw_idx
                   if isinstance(raw_idx, int) and not isinstance(raw_idx, bool)
                   and raw_idx >= 0 else None)
        raw_rect = entry.get("rect")
        try:
            rect = (tuple(int(v) for v in raw_rect)
                    if isinstance(raw_rect, (list, tuple))
                    and len(raw_rect) == 4 else (0, 0, 0, 0))
        except Exception:
            rect = (0, 0, 0, 0)
        return cls(
            key=str(entry.get("key") or ""),
            iface=str(entry.get("iface") or ""),
            device=str(entry.get("device") or ""),
            name=str(entry.get("name") or ""),
            rect=rect,
            hmon=entry.get("hmon"),
            primary=bool(entry.get("primary", False)),
            sbc_index=sbc_idx,
            sbc_method=(str(entry.get("sbc_method"))
                        if entry.get("sbc_method") is not None else None),
            values=list(_triple(values, DEFAULT_VALUES)),
            dim=_clamp(dim, 0),
            original_brightness=original,
            last_applied_brightness=last_applied,
            input_source=valid_input_code(input_source),
            online=online,
            order=order,
        )


@dataclass(frozen=True)
class Selection:
    brightness: int
    night_light: int
    contrast: int
    dim: int


@dataclass(frozen=True)
class PresetSnapshot:
    all_values: tuple[int, int, int]
    monitors: Mapping[str, tuple[int, int, int]]
    dim_all: int
    dims: Mapping[str, int]


@dataclass
class AppState:
    monitors: dict[str, MonitorState] = field(default_factory=dict)
    order: list[str] = field(default_factory=list)
    target: str = "all"
    all_values: list[int] = field(default_factory=lambda: list(DEFAULT_VALUES))
    dim_all: int = 0
    preset: PresetSnapshot | None = None
    show_contrast: bool = False
    orphan_originals: dict[str, int | None] = field(default_factory=dict)
    orphan_last_applied: dict[str, int | None] = field(default_factory=dict)

    # ---- derived selection ------------------------------------------------
    def live_monitors(self) -> list[MonitorState]:
        return [self.monitors[key] for key in self.order
                if key in self.monitors and self.monitors[key].online]

    def live_keys(self) -> set[str]:
        return {m.key for m in self.live_monitors()}

    def target_values(self) -> list[int]:
        live = self.live_monitors()
        if self.target == "all":
            if not live:
                return list(self.all_values)
            return [max(m.values[i] for m in live) for i in range(3)]
        m = self.monitors.get(self.target)
        if m is None or not m.online:
            return list(self.all_values)
        return list(m.values)

    def target_dim(self) -> int:
        live = self.live_monitors()
        if self.target == "all":
            return max((m.dim for m in live), default=0)
        m = self.monitors.get(self.target)
        return m.dim if m is not None and m.online else 0

    def selection(self) -> Selection:
        values = self.target_values()
        return Selection(values[0], values[1], values[2], self.target_dim())

    def values_are_mixed(self, pos: int) -> bool:
        if self.target != "all":
            return False
        live = self.live_monitors()
        return len({m.values[pos] for m in live}) > 1

    def dim_is_mixed(self) -> bool:
        if self.target != "all":
            return False
        live = self.live_monitors()
        return len({m.dim for m in live}) > 1

    @property
    def preset_active(self) -> bool:
        return self.preset is not None

    # ---- originals / last applied (live + orphaned monitors) --------------
    def original_map(self) -> dict[str, int | None]:
        result = dict(self.orphan_originals)
        result.update({
            key: m.original_brightness
            for key, m in self.monitors.items()
        })
        return result

    def last_applied_map(self) -> dict[str, int | None]:
        result = dict(self.orphan_last_applied)
        result.update({
            key: m.last_applied_brightness
            for key, m in self.monitors.items()
        })
        return result

    def set_original_map(self, values: Mapping[str, int | None]) -> None:
        orphans: dict[str, int | None] = {}
        for key, value in values.items():
            value = valid_original_brightness(value)
            m = self.monitors.get(key)
            if m is not None:
                m.original_brightness = value
            else:
                orphans[key] = value
        self.orphan_originals = orphans

    def set_last_applied_map(self, values: Mapping[str, int | None]) -> None:
        orphans: dict[str, int | None] = {}
        for key, value in values.items():
            value = valid_original_brightness(value)
            m = self.monitors.get(key)
            if m is not None:
                m.last_applied_brightness = value
            else:
                orphans[key] = value
        self.orphan_last_applied = orphans

    # ---- config -----------------------------------------------------------
    @classmethod
    def from_config(cls, raw: Mapping[str, Any] | None,
                    monitors: Sequence[Mapping[str, Any]],
                    current_brightness: Mapping[str, int | None] | None = None,
                    first_run: bool = False) -> "AppState":
        raw = raw if isinstance(raw, Mapping) else {}
        all_raw = raw.get("all")
        if not (isinstance(all_raw, (list, tuple)) and len(all_raw) == 3):
            all_raw = raw.get("user")
        if not (isinstance(all_raw, (list, tuple)) and len(all_raw) == 3):
            all_raw = DEFAULT_VALUES
        all_values = _triple(all_raw)
        saved_monitors = raw.get("monitors")
        if not isinstance(saved_monitors, Mapping):
            saved_monitors = {}
        dim_all = _clamp(raw.get("dim_all", 0), 0)
        saved_dims = raw.get("dim_monitors")
        if not isinstance(saved_dims, Mapping):
            saved_dims = {}
        saved_orig_raw = raw.get("original_brightness")
        saved_last = raw.get("last_applied_brightness")
        if not isinstance(saved_last, Mapping):
            saved_last = {}
        current_brightness = current_brightness or {}
        clean_start = bool(raw.get("clean_exit", True))

        def saved_original(key: str, idx: int | None) -> int | None:
            if isinstance(saved_orig_raw, Mapping):
                return saved_orig_raw.get(key)
            if (isinstance(saved_orig_raw, list)
                    and idx is not None and idx < len(saved_orig_raw)):
                return saved_orig_raw[idx]
            return None

        state = cls(
            all_values=all_values,
            dim_all=dim_all,
            show_contrast=bool(raw.get("show_contrast", False)),
        )
        for pos, entry in enumerate(monitors):
            if not isinstance(entry, Mapping):
                continue
            key = str(entry.get("key") or "")
            if not key:
                continue
            record = saved_monitors.get(key)
            values = all_values
            if isinstance(record, Mapping):
                raw_values = record.get("values")
                if (isinstance(raw_values, (list, tuple))
                        and len(raw_values) == 3):
                    values = _triple(raw_values, DEFAULT_VALUES)
            raw_sbc_index = entry.get("sbc_index")
            sbc_idx = (raw_sbc_index
                       if isinstance(raw_sbc_index, int)
                       and not isinstance(raw_sbc_index, bool)
                       and raw_sbc_index >= 0
                       else None)
            current = current_brightness.get(key)
            original = bootstrap_original_brightness(
                current=current,
                saved_original=saved_original(key, sbc_idx),
                saved_last_applied=saved_last.get(key),
                clean_start=clean_start,
                first_run=first_run,
            )
            if key not in state.monitors:
                state.order.append(key)
            state.monitors[key] = MonitorState.from_entry(
                entry,
                values=values,
                dim=saved_dims.get(key, dim_all),
                original=original,
                last_applied=bootstrap_last_applied(
                    current, saved_last.get(key)),
                input_source=(record.get("input_source")
                              if isinstance(record, Mapping) else None),
                order=pos,
            )
        # Monitors known from config but absent from this enumeration stay
        # offline with their saved values/dims/original/last.
        for key, record in saved_monitors.items():
            if key in state.monitors or not isinstance(record, Mapping):
                continue
            raw_values = record.get("values")
            values = (all_values if not isinstance(raw_values, (list, tuple))
                      or len(raw_values) != 3
                      else _triple(raw_values, DEFAULT_VALUES))
            state.monitors[key] = MonitorState.from_entry(
                {"key": key, "name": record.get("name", "")},
                values=values,
                dim=saved_dims.get(key, dim_all),
                original=valid_original_brightness(saved_original(key, None)),
                last_applied=valid_original_brightness(
                    saved_last.get(key)),
                input_source=record.get("input_source"),
                order=len(state.order),
                online=False,
            )
            state.order.append(key)
        target = raw.get("target")
        state.target = (target if target in state.monitors
                        and state.monitors[target].online else "all")
        if isinstance(saved_orig_raw, Mapping):
            for key, value in saved_orig_raw.items():
                if key not in state.monitors:
                    state.orphan_originals[key] = \
                        valid_original_brightness(value)
        for key, value in saved_last.items():
            if key not in state.monitors:
                state.orphan_last_applied[key] = \
                    valid_original_brightness(value)
        return state

    def to_config(self, preferences: Mapping[str, Any] | None = None,
                  clean_exit: bool = False,
                  preset_active: bool | None = None) -> dict[str, Any]:
        prefs = dict(preferences or {})
        active = self.preset_active if preset_active is None else preset_active

        def record(m: "MonitorState") -> dict[str, Any]:
            entry: dict[str, Any] = {"name": m.name, "values": list(m.values)}
            if m.input_source is not None:
                entry["input_source"] = m.input_source
            return entry

        data: dict[str, Any] = {
            "mode": "default" if active else "user",
            "target": self.target,
            "all": list(self.all_values),
            "user": list(self.all_values),
            "monitors": {
                key: record(m) for key, m in self.monitors.items()
            },
            "dim_all": int(self.dim_all),
            "dim_monitors": {key: int(m.dim)
                             for key, m in self.monitors.items()},
            "original_brightness": {
                **self.orphan_originals,
                **{key: m.original_brightness
                   for key, m in self.monitors.items()},
            },
            "last_applied_brightness": {
                **self.orphan_last_applied,
                **{key: m.last_applied_brightness
                   for key, m in self.monitors.items()},
            },
            "show_contrast": bool(self.show_contrast),
            "clean_exit": bool(clean_exit),
        }
        data.update(prefs)
        return data


class DimMap(MutableMapping[str, int]):
    """Mapping view of per-monitor dim values backed by AppState.

    Lets the application keep using ``dim_values[key]`` while MonitorState
    stays the single source of truth. ``online_only`` filters iteration and
    length to connected monitors.
    """

    def __init__(self, state: AppState, online_only: bool = False):
        self._state = state
        self._online_only = online_only

    def _keys(self):
        for key, monitor in self._state.monitors.items():
            if not self._online_only or monitor.online:
                yield key

    def _monitor(self, key: str) -> MonitorState:
        monitor = self._state.monitors[key]
        if self._online_only and not monitor.online:
            raise KeyError(key)
        return monitor

    def __getitem__(self, key: str) -> int:
        return self._monitor(key).dim

    def __setitem__(self, key: str, value: Any) -> None:
        self._monitor(key).dim = _clamp(value, 0)

    def __delitem__(self, key: str) -> None:
        self._monitor(key)
        del self._state.monitors[key]

    def __iter__(self):
        return self._keys()

    def __contains__(self, key: object) -> bool:
        monitor = self._state.monitors.get(key)
        if monitor is None:
            return False
        return not self._online_only or monitor.online

    def __len__(self) -> int:
        return sum(1 for _ in self._keys())

    def __repr__(self) -> str:
        return f"DimMap({dict(self)!r})"


class _MonitorFieldMap(MutableMapping[str, int | None]):
    """Mapping view of an int|None field on MonitorState plus orphan keys."""

    _field = ""
    _orphan_attr = ""

    def __init__(self, state: AppState):
        self._state = state

    def _orphans(self) -> dict[str, int | None]:
        return getattr(self._state, self._orphan_attr)

    def __getitem__(self, key: str) -> int | None:
        monitor = self._state.monitors.get(key)
        if monitor is not None:
            return getattr(monitor, self._field)
        return self._orphans()[key]

    def __setitem__(self, key: str, value: Any) -> None:
        value = valid_original_brightness(value)
        monitor = self._state.monitors.get(key)
        if monitor is not None:
            setattr(monitor, self._field, value)
        else:
            self._orphans()[key] = value

    def __delitem__(self, key: str) -> None:
        monitor = self._state.monitors.get(key)
        if monitor is not None:
            setattr(monitor, self._field, None)
        else:
            del self._orphans()[key]

    def __iter__(self):
        seen = set()
        for key in self._state.monitors:
            yield key
            seen.add(key)
        for key in self._orphans():
            if key not in seen:
                yield key

    def __len__(self) -> int:
        extra = set(self._orphans()) - set(self._state.monitors)
        return len(self._state.monitors) + len(extra)

    def __repr__(self) -> str:
        return f"{type(self).__name__}({dict(self)!r})"


class OriginalMap(_MonitorFieldMap):
    _field = "original_brightness"
    _orphan_attr = "orphan_originals"


class LastAppliedMap(_MonitorFieldMap):
    _field = "last_applied_brightness"
    _orphan_attr = "orphan_last_applied"


class MonitorValuesMap(Mapping[str, list[int]]):
    """Read-only live view of MonitorState.values lists."""

    def __init__(self, state: AppState):
        self._state = state

    def __getitem__(self, key: str) -> list[int]:
        monitor = self._state.monitors[key]
        if not monitor.online:
            raise KeyError(key)
        return monitor.values

    def __iter__(self):
        for key, monitor in self._state.monitors.items():
            if monitor.online:
                yield key

    def __contains__(self, key: object) -> bool:
        monitor = self._state.monitors.get(key)
        return monitor is not None and monitor.online

    def __len__(self) -> int:
        return sum(1 for _ in self.__iter__())

    def __repr__(self) -> str:
        return f"MonitorValuesMap({dict(self)!r})"
