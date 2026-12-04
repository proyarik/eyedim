"""Tray menu construction (phase 4).

``pystray`` is injected so the menu structure can be tested with a fake.
"""

from __future__ import annotations

from typing import Any, Callable, Mapping


def build_tray_icon(pystray: Any, *,
                    icon_image,
                    title: str,
                    translate: Callable[[str], str],
                    actions: Mapping[str, Callable],
                    theme):
    def label(key: str):
        return lambda item: translate(key)

    def theme_label(item):
        current = theme() if callable(theme) else theme
        key = ("menu_theme_dark" if current == "light"
               else "menu_theme_light")
        return translate(key)

    return pystray.Icon(
        "Eyedim",
        icon_image,
        title,
        pystray.Menu(
            pystray.MenuItem(
                label("menu_settings"), actions["settings"], default=True),
            pystray.MenuItem(label("menu_panel_test"), actions["panel_test"]),
            pystray.MenuItem(label("menu_about"), actions["about"]),
            pystray.MenuItem(
                label("menu_autostart"), actions["autostart"],
                checked=lambda item: actions["autostart_checked"]()),
            pystray.MenuItem(label("menu_lang"), actions["language"]),
            pystray.MenuItem(theme_label, actions["theme"]),
            pystray.MenuItem(label("menu_reset_dim"), actions["reset_dim"]),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem(label("menu_exit"), actions["quit"]),
        ),
    )
