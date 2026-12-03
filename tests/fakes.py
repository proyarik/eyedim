"""Fakes for monitor enumeration / refresh tests.

No real Win32 or screen_brightness_control calls are made.
"""

from __future__ import annotations


class FakeMonitorApi:
    def __init__(self, raw=None, info=None, info_errors=None,
                 iface=None, names=None, screen=(1920, 1080),
                 enum_error=None, screen_error=None):
        self.raw = list(raw or [])
        self.info = dict(info or {})
        self.info_errors = set(info_errors or ())
        self.iface = dict(iface or {})
        self.names = dict(names or {})
        self.screen = screen
        self.enum_error = enum_error
        self.screen_error = screen_error
        self.calls = []

    def enum_display_monitors(self):
        self.calls.append(("enum",))
        if self.enum_error is not None:
            raise self.enum_error
        return list(self.raw)

    def monitor_info(self, handle):
        self.calls.append(("info", handle))
        if handle in self.info_errors:
            raise RuntimeError(f"monitor info failed for {handle}")
        return self.info.get(handle, {})

    def interface_id(self, device):
        self.calls.append(("iface", device))
        value = self.iface.get(device, device)
        if isinstance(value, Exception):
            raise value
        return value

    def friendly_name(self, device):
        self.calls.append(("name", device))
        value = self.names.get(device, device)
        if isinstance(value, Exception):
            raise value
        return value

    def screen_size(self):
        self.calls.append(("screen",))
        if self.screen_error is not None:
            raise self.screen_error
        return self.screen


class FakeBrightnessApi:
    def __init__(self, infos=None, info_error=None, reads=None,
                 get_error=None):
        self.infos = list(infos or [])
        self.info_error = info_error
        self.reads = dict(reads or {})
        self.get_error = get_error
        self.calls = []

    def list_monitors_info(self):
        self.calls.append(("infos",))
        if self.info_error is not None:
            raise self.info_error
        return list(self.infos)

    def get_brightness(self, index):
        self.calls.append(("get", index))
        if self.get_error is not None:
            raise self.get_error
        value = self.reads.get(index)
        return [] if value is None else [value]

    def set_brightness(self, value, index):
        self.calls.append(("set", index, value))


class RecordingLogger:
    def __init__(self):
        self.messages = []

    def __call__(self, message):
        self.messages.append(str(message))

    def contains(self, fragment):
        return any(fragment in message for message in self.messages)
