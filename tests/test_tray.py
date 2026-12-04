"""Tests for tray menu construction (phase 4)."""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from eyedim_tray import build_tray_icon  # noqa: E402


class FakeMenu:
    SEPARATOR = object()

    def __init__(self, *items):
        self.items = items


class FakeMenuItem:
    def __init__(self, text, callback, default=False, checked=None):
        self.text = text
        self.callback = callback
        self.default = default
        self.checked = checked


class FakeIcon:
    def __init__(self, name, image, title, menu):
        self.name = name
        self.image = image
        self.title = title
        self.menu = menu


class FakePystray:
    Menu = FakeMenu
    MenuItem = FakeMenuItem
    Icon = FakeIcon


def translate(key):
    return key


class TestTrayMenu(unittest.TestCase):
    def _build(self, theme="light"):
        self.autostart = []
        self.actions = {
            "settings": lambda *a: None,
            "panel_test": lambda *a: None,
            "about": lambda *a: None,
            "autostart": lambda *a: None,
            "autostart_checked": lambda: self.autostart.append(1) or True,
            "language": lambda *a: None,
            "theme": lambda *a: None,
            "reset_dim": lambda *a: None,
            "quit": lambda *a: None,
        }
        self.theme = [theme]
        return build_tray_icon(
            FakePystray,
            icon_image="IMG",
            title="Title",
            translate=translate,
            actions=self.actions,
            theme=lambda: self.theme[0],
        )

    def test_structure(self):
        icon = self._build()
        self.assertEqual(icon.name, "Eyedim")
        self.assertEqual(icon.image, "IMG")
        self.assertEqual(icon.title, "Title")
        items = icon.menu.items
        self.assertEqual(len(items), 9)
        self.assertIs(items[7], FakeMenu.SEPARATOR)
        self.assertTrue(items[0].default)
        self.assertEqual(items[0].text(None), "menu_settings")
        self.assertEqual(items[1].text(None), "menu_panel_test")
        self.assertIs(items[0].callback, self.actions["settings"])

    def test_theme_label_is_dynamic(self):
        icon = self._build("light")
        theme_item = icon.menu.items[5]
        self.assertEqual(theme_item.text(None), "menu_theme_dark")
        self.theme[0] = "dark"
        self.assertEqual(theme_item.text(None), "menu_theme_light")

    def test_autostart_checked_uses_callback(self):
        icon = self._build()
        item = icon.menu.items[3]
        self.assertTrue(item.checked(None))
        self.assertEqual(self.autostart, [1])


if __name__ == "__main__":
    unittest.main()
