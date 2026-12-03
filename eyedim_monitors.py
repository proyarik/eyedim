"""Monitor discovery and SBC index mapping for Eyedim.

This module has no Tk or application imports and no side effects at import
time. Win32 and screen_brightness_control access is hidden behind small
adapters so tests can use fakes without touching real hardware.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, replace
from typing import Any, Callable, Iterable, Mapping, Protocol, Sequence

Rect = tuple[int, int, int, int]

Logger = Callable[[str], None]


def _log(logger: Logger | None, message: str) -> None:
    if logger is not None:
        logger(message)


@dataclass(frozen=True)
class RawMonitor:
    handle: int | None
    rect: Rect
    device: str
    iface: str
    name: str
    primary: bool
    index: int = 0

    @property
    def key(self) -> str:
        return monitor_key(self.iface)


@dataclass(frozen=True)
class EnumerationResult:
    monitors: tuple[RawMonitor, ...]
    failures: tuple[str, ...] = ()
    used_fallback: bool = False

    @property
    def complete(self) -> bool:
        return not self.failures and not self.used_fallback


@dataclass(frozen=True)
class SbcMatch:
    key: str
    index: int | None
    method: str | None
    name: str | None
    warning: str | None = None


@dataclass(frozen=True)
class MonitorEnumeration:
    result: EnumerationResult
    matches: tuple[SbcMatch, ...]
    monitors: tuple[dict[str, Any], ...]


class MonitorApi(Protocol):
    """OS-level monitor enumeration, injectable for tests."""

    def enum_display_monitors(self) -> list[tuple[int, Rect]]: ...

    def monitor_info(self, handle: int) -> Mapping[str, Any]: ...

    def interface_id(self, device: str) -> str: ...

    def friendly_name(self, device: str) -> str: ...

    def screen_size(self) -> tuple[int, int]: ...


class Win32MonitorApi:
    """Real Windows implementation; imports win32api lazily on use."""

    def enum_display_monitors(self) -> list[tuple[int, Rect]]:
        import win32api

        out = []
        for handle, _dc, rect in win32api.EnumDisplayMonitors():
            out.append((
                handle.handle,
                (int(rect[0]), int(rect[1]), int(rect[2]), int(rect[3])),
            ))
        return out

    def monitor_info(self, handle: int) -> Mapping[str, Any]:
        import win32api

        return win32api.GetMonitorInfo(handle)

    def interface_id(self, device: str) -> str:
        import win32api

        dev = win32api.EnumDisplayDevices(device, 0, 1)
        return dev.DeviceID or device

    def friendly_name(self, device: str) -> str:
        import win32api

        dev = win32api.EnumDisplayDevices(device, 0, 0)
        name = (dev.DeviceString or "").strip()
        return name or device

    def screen_size(self) -> tuple[int, int]:
        import ctypes

        user32 = ctypes.windll.user32
        return (int(user32.GetSystemMetrics(0)) or 1920,
                int(user32.GetSystemMetrics(1)) or 1080)


class BrightnessApi(Protocol):
    """screen_brightness_control facade, injectable for tests."""

    def list_monitors_info(self) -> list[Mapping[str, Any]]: ...

    def get_brightness(self, index: int) -> list[int] | None: ...

    def set_brightness(self, value: int, index: int) -> None: ...


class SbcBrightnessApi:
    """Real screen_brightness_control implementation, imported lazily."""

    def list_monitors_info(self) -> list[Mapping[str, Any]]:
        import screen_brightness_control as sbc

        return sbc.list_monitors_info()

    def get_brightness(self, index: int) -> list[int] | None:
        import screen_brightness_control as sbc

        return sbc.get_brightness(display=index)

    def set_brightness(self, value: int, index: int) -> None:
        import screen_brightness_control as sbc

        sbc.set_brightness(int(value), display=index)


def monitor_key(iface_id: str) -> str:
    return hashlib.sha1(iface_id.encode("utf-8", "ignore")).hexdigest()[:10]


def _fallback_monitor(api: MonitorApi, logger: Logger | None) -> RawMonitor | None:
    try:
        w, h = api.screen_size()
        w = int(w) or 1920
        h = int(h) or 1080
    except Exception as exc:
        _log(logger, f"monitor enumeration fallback failed: {exc!r}")
        return None
    return RawMonitor(
        handle=None,
        rect=(0, 0, int(w), int(h)),
        device=r"\\.\DISPLAY1",
        iface="primary",
        name="Display",
        primary=True,
    )


def enumerate_monitors(api: MonitorApi | None = None,
                       logger: Logger | None = None) -> EnumerationResult:
    """Enumerate displays; one broken display must not hide the others."""
    api = api or Win32MonitorApi()
    failures: list[str] = []
    monitors: list[RawMonitor] = []

    try:
        raw_monitors = list(api.enum_display_monitors() or [])
    except Exception as exc:
        raw_monitors = []
        failures.append(f"EnumDisplayMonitors: {exc!r}")
        _log(logger, f"monitor enumeration failed: {exc!r}")

    for handle, rect in raw_monitors:
        try:
            info = api.monitor_info(handle)
            device = info.get("Device", "")
            if not isinstance(device, str):
                # The old implementation failed on _monitor_key(None) and
                # skipped such a display; keep that behaviour explicit.
                raise ValueError(f"invalid device name {device!r}")
            try:
                iface = api.interface_id(device) or device
            except Exception as exc:
                _log(logger, f"monitor {device!r}: interface lookup failed: {exc!r}")
                iface = device
            if not isinstance(iface, str):
                # Old code raised inside _monitor_key() and skipped the
                # display; keep that behaviour for injected APIs.
                raise ValueError(f"invalid interface id {iface!r}")
            try:
                name = api.friendly_name(device) or device
            except Exception as exc:
                _log(logger, f"monitor {device!r}: name lookup failed: {exc!r}")
                name = device
            if not isinstance(name, str):
                name = device
            monitors.append(RawMonitor(
                handle=handle,
                rect=(int(rect[0]), int(rect[1]),
                      int(rect[2]), int(rect[3])),
                device=device,
                iface=iface,
                name=name,
                primary=bool(info.get("Flags", 0) & 1),
            ))
        except Exception as exc:
            failures.append(f"display {handle!r}: {exc!r}")

    if failures:
        _log(logger,
             f"monitor enumeration: skipped {len(failures)} display(s): "
             f"{failures[0]}")

    used_fallback = False
    if not monitors:
        fallback = _fallback_monitor(api, logger)
        if fallback is None:
            return EnumerationResult((), tuple(failures), False)
        monitors.append(fallback)
        used_fallback = True

    monitors.sort(key=lambda m: (0 if m.primary else 1,
                                 m.rect[1], m.rect[0]))
    monitors = [replace(m, index=i) for i, m in enumerate(monitors)]
    return EnumerationResult(tuple(monitors), tuple(failures), used_fallback)


def map_sbc_indices(monitors: Sequence[RawMonitor],
                    infos: Sequence[Mapping[str, Any]],
                    logger: Logger | None = None) -> list[SbcMatch]:
    """Map each monitor to a screen_brightness_control display index.

    Returns matches aligned with ``monitors`` (same order and length).
    Ambiguous or duplicate matches are rejected with ``index=None``.
    ``infos`` positions are kept 1:1 with the input sequence: a non-dict
    entry is skipped, but it still occupies its original SBC index.
    """
    infos = list(infos or [])
    monitors = list(monitors or [])
    used: set[int] = set()
    matches: list[SbcMatch] = []

    for m in monitors:
        warning = None
        index: int | None = None
        method: str | None = None
        new_name: str | None = None
        haystack = f"{m.iface} {m.device}"
        candidates: dict[int, Mapping[str, Any]] = {}

        serial_matches = []
        for pos, info in enumerate(infos):
            if not isinstance(info, dict):
                continue
            serial = str(info.get("serial") or "").strip()
            uid = str(info.get("uid") or "").strip()
            serial_ok = len(serial) >= 4 and serial in haystack
            uid_ok = len(uid) >= 3 and ("UID" + uid) in haystack
            if serial_ok or uid_ok:
                serial_matches.append((pos, info))
        for pos, info in serial_matches:
            candidates[pos] = info

        if not candidates:
            for pos, info in enumerate(infos):
                if not isinstance(info, dict):
                    continue
                name = str(info.get("name") or "").strip()
                model = str(info.get("model") or "").strip()
                if not name:
                    continue
                name_ok = (name == m.name
                           or (model and (model in m.name
                                          or model.lower() in haystack.lower())))
                if name_ok:
                    candidates[pos] = info

        if len(candidates) == 1:
            index, info = next(iter(candidates.items()))
            if index in used:
                warning = f"duplicate index {index} for {m.name!r}"
                _log(logger, f"sbc: {warning}")
                index = None
            else:
                used.add(index)
                name = str(info.get("name") or "").strip()
                if name and name != "Generic PnP Monitor":
                    new_name = name
                method = str(info.get("method") or "")
        elif len(candidates) > 1:
            warning = (f"ambiguous mapping for {m.name} "
                       f"({len(candidates)} candidates)")
            _log(logger, f"sbc: {warning}")
        elif len(monitors) == 1 and len(infos) == 1:
            index = 0
            used.add(0)
        else:
            warning = f"no reliable mapping for {m.name!r} iface={m.iface!r}"
            _log(logger, f"sbc: {warning}")

        matches.append(SbcMatch(
            key=m.key, index=index, method=method,
            name=new_name, warning=warning))
    return matches


def sbc_index(monitor: Mapping[str, Any] | object | None) -> int | None:
    """Return a valid SBC index from a monitor dict or MonitorState."""
    if not monitor:
        return None
    if isinstance(monitor, Mapping):
        index = monitor.get("sbc_index")
    else:
        index = getattr(monitor, "sbc_index", None)
    return (index if isinstance(index, int) and not isinstance(index, bool)
            and index >= 0 else None)


def monitor_dicts(result: EnumerationResult,
                  matches: Sequence[SbcMatch]) -> list[dict[str, Any]]:
    """Combine enumeration and SBC mapping into the legacy dict shape."""
    matches = list(matches)
    if len(result.monitors) != len(matches):
        raise ValueError(
            "monitor/match length mismatch: "
            f"{len(result.monitors)} != {len(matches)}")
    out: list[dict[str, Any]] = []
    for raw, match in zip(result.monitors, matches, strict=True):
        out.append({
            "key": raw.key,
            "iface": raw.iface,
            "device": raw.device,
            "name": match.name or raw.name,
            "rect": raw.rect,
            "hmon": raw.handle,
            "primary": raw.primary,
            "index": raw.index,
            "sbc_index": match.index,
            "sbc_method": match.method,
        })
    return out


def enumerate_monitor_snapshot(
        logger: Logger | None = None,
        api: MonitorApi | None = None,
        brightness_api: BrightnessApi | None = None) -> MonitorEnumeration:
    """Enumerate monitors, map SBC indices and return all details."""
    result = enumerate_monitors(api=api, logger=logger)
    infos: Iterable[Mapping[str, Any]] = []
    try:
        infos = (brightness_api or SbcBrightnessApi()).list_monitors_info()
    except Exception as exc:
        _log(logger, f"sbc: list_monitors_info failed: {exc!r}")
    if not isinstance(infos, list):
        infos = []
    matches = map_sbc_indices(result.monitors, infos, logger=logger)
    monitors = monitor_dicts(result, matches)

    counts: dict[str, int] = {}
    for m in monitors:
        counts[m["key"]] = counts.get(m["key"], 0) + 1
    duplicates = {key for key, count in counts.items() if count > 1}
    for m in monitors:
        if m["key"] in duplicates:
            # The app keys settings by monitor key, so two displays with the
            # same interface would share settings and could be controlled
            # through the wrong SBC index. Disable SBC for both.
            m["sbc_index"] = None
            m["sbc_method"] = None
    for key in sorted(duplicates):
        _log(logger,
             f"monitor: duplicate key {key}; SBC control disabled for "
             "these displays")
    return MonitorEnumeration(
        result=result,
        matches=tuple(matches),
        monitors=tuple(monitors))


def enumerate_monitor_dicts(logger: Logger | None = None,
                            api: MonitorApi | None = None,
                            brightness_api: BrightnessApi | None = None
                            ) -> list[dict[str, Any]]:
    """Legacy-style entry point used by eyedim.pyw during the migration."""
    snapshot = enumerate_monitor_snapshot(
        logger=logger, api=api, brightness_api=brightness_api)
    return list(snapshot.monitors)
