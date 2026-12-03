import pystray

def _tray_debug(text):
    line = f"{time.strftime('%Y-%m-%d %H:%M:%S')} {text}\n"
    try:
        base = os.path.dirname(sys.executable) if getattr(sys, "frozen", False) else os.path.dirname(os.path.abspath(__file__))
        folders = [os.path.join(os.environ.get("APPDATA", ""), "Eyedim"), base]
        for folder in folders:
            try:
                os.makedirs(folder, exist_ok=True)
                path = os.path.join(folder, "tray.log")
                try:
                    if os.path.getsize(path) > 512 * 1024:
                        old = path + ".1"
                        try:
                            os.remove(old)
                        except FileNotFoundError:
                            pass
                        os.replace(path, old)
                except OSError:
                    pass
                with open(path, "a", encoding="utf-8") as f:
                    f.write(line)
            except Exception:
                pass
    except Exception:
        pass

def _ensure_writable_temp():
    import tempfile
    base = os.path.dirname(sys.executable) if getattr(sys, "frozen", False) else os.path.dirname(os.path.abspath(__file__))
    candidates = [os.path.join(base, "temp"),
                  os.path.join(os.environ.get("LOCALAPPDATA", ""), "Eyedim", "temp"),
                  os.path.join(os.environ.get("TEMP", ""), "")]
    for folder in candidates:
        try:
            if not folder:
                continue
            os.makedirs(folder, exist_ok=True)
            probe = os.path.join(folder, ".write_test")
            with open(probe, "w") as f:
                f.write("ok")
            os.remove(probe)
            os.environ["TEMP"] = folder
            os.environ["TMP"] = folder
            tempfile.tempdir = folder
            _tray_debug(f"temp={folder}")
            return folder
        except Exception:
            continue
    return None

try:
    from pystray._util import win32 as _pystray_win32
    _pystray_cwmfe = _pystray_win32.ChangeWindowMessageFilterEx
    _pystray_sni = _pystray_win32.Shell_NotifyIcon

    def _safe_change_window_message_filter_ex(*args, **kwargs):
        try:
            return _pystray_cwmfe(*args, **kwargs)
        except Exception:
            return None

    def _logged_shell_notify_icon(code, data):
        global _tray_icon_added
        result = _pystray_sni(code, data)
        err = ctypes.get_last_error()
        if code == 0:
            _tray_icon_added = bool(result)
        _tray_debug(f"Shell_NotifyIcon code={code} result={result} error={err}")
        return result

    _pystray_win32.ChangeWindowMessageFilterEx = _safe_change_window_message_filter_ex
    _pystray_win32.Shell_NotifyIcon = _logged_shell_notify_icon
except Exception:
    pass
from PIL import Image, ImageDraw, ImageFont
import tkinter as tk
import tkinter.font as tkfont
import screen_brightness_control as sbc
import win32gui
import win32api
import ctypes
from ctypes import wintypes
import math
import sys
import os
import winreg
import threading
import queue
import urllib.request
import urllib.parse
import webbrowser
import io
import json
import re
import hashlib
import time
from collections import OrderedDict

from eyedim_core import (
    build_gamma_ramp,
    clamp_percent as _clamp,
    dim_alpha as _dim_alpha,
    gamma_pairs_for_monitors,
    gamma_state_value as _gamma_state_value,
    monitor_gamma_pair,
    plan_brightness_restore,
    valid_original_brightness as _valid_original_brightness,
)

# --- SYSTEM CONSTANTS ---
DWMWA_WINDOW_CORNER_PREFERENCE = 33
DWMWA_USE_IMMERSIVE_DARK_MODE = 20
DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2 = -4
_DPI_CONTEXT_MASK = (1 << (ctypes.sizeof(ctypes.c_void_p) * 8)) - 1
_DPI_AWARE_CONTEXT = ctypes.c_void_p(
    DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2 & _DPI_CONTEXT_MASK)
# --- DPI / CLEARTYPE (process level, must run before Tk) ---
def _enable_process_dpi_awareness():
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
        return
    except Exception:
        pass
    try:
        ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass

_enable_process_dpi_awareness()

# --- PRIVATE WINAPI INSTANCES (do not share prototypes with pywin32/sbc) ---
def _load_windll(name):
    try:
        return ctypes.WinDLL(name, use_last_error=True)
    except Exception:
        try:
            return ctypes.windll.LoadLibrary(name)
        except Exception:
            return None

_user32 = _load_windll("user32")
_gdi32 = _load_windll("gdi32")
_kernel32 = _load_windll("kernel32")
_shell32 = _load_windll("shell32")
_dxva2 = _load_windll("dxva2")
_dwmapi = _load_windll("dwmapi")
_wtsapi32 = _load_windll("wtsapi32")

# --- WINAPI PROTOTYPES (64-bit safe) ---
_winapi_error = None
_GetWindowLong = None
_SetWindowLong = None

def _init_winapi():
    global _winapi_error, _GetWindowLong, _SetWindowLong
    try:
        is_64bit = sys.maxsize > 2 ** 32
        _GetWindowLong = (_user32.GetWindowLongPtrW if is_64bit
                          else _user32.GetWindowLongW)
        _SetWindowLong = (_user32.SetWindowLongPtrW if is_64bit
                          else _user32.SetWindowLongW)

        _user32.GetDC.argtypes = [wintypes.HWND]
        _user32.GetDC.restype = wintypes.HDC
        _user32.ReleaseDC.argtypes = [wintypes.HWND, wintypes.HDC]
        _user32.ReleaseDC.restype = ctypes.c_int
        _user32.GetCursorPos.argtypes = [ctypes.POINTER(wintypes.POINT)]
        _user32.GetCursorPos.restype = wintypes.BOOL

        _gdi32.GetPixel.argtypes = [wintypes.HDC, ctypes.c_int, ctypes.c_int]
        _gdi32.GetPixel.restype = wintypes.DWORD
        _gdi32.SetDeviceGammaRamp.argtypes = [
            wintypes.HDC, ctypes.POINTER(ctypes.c_ushort)]
        _gdi32.SetDeviceGammaRamp.restype = wintypes.BOOL

        _GetWindowLong.argtypes = [wintypes.HWND, ctypes.c_int]
        _GetWindowLong.restype = ctypes.c_ssize_t
        _SetWindowLong.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_ssize_t]
        _SetWindowLong.restype = ctypes.c_ssize_t
        _user32.SetWindowPos.argtypes = [
            wintypes.HWND, wintypes.HWND,
            ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
            wintypes.UINT]
        _user32.SetWindowPos.restype = wintypes.BOOL

        _user32.SetTimer.argtypes = [
            wintypes.HWND, ctypes.c_size_t, wintypes.UINT, ctypes.c_void_p]
        _user32.SetTimer.restype = ctypes.c_size_t
        _user32.KillTimer.argtypes = [wintypes.HWND, ctypes.c_size_t]
        _user32.KillTimer.restype = wintypes.BOOL
        _user32.MonitorFromPoint.argtypes = [wintypes.POINT, wintypes.DWORD]
        _user32.MonitorFromPoint.restype = wintypes.HMONITOR
        _user32.GetMonitorInfoW.argtypes = [wintypes.HMONITOR, ctypes.c_void_p]
        _user32.GetMonitorInfoW.restype = wintypes.BOOL
        _user32.UnregisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int]
        _user32.UnregisterHotKey.restype = wintypes.BOOL
        if _dwmapi is not None:
            _dwmapi.DwmSetWindowAttribute.argtypes = [
                wintypes.HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD]
            _dwmapi.DwmSetWindowAttribute.restype = ctypes.c_long
    except Exception as exc:
        _winapi_error = exc
        try:
            _tray_debug(f"winapi prototypes failed: {exc!r}")
        except Exception:
            pass

_init_winapi()
HWND_TOPMOST = wintypes.HWND(-1)
HWND_TOP = wintypes.HWND(0)

class _MONITORINFO(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD),
                ("rcMonitor", wintypes.RECT),
                ("rcWork", wintypes.RECT),
                ("dwFlags", wintypes.DWORD)]

def _monitor_work_area_at(x, y):
    try:
        pt = wintypes.POINT(int(x), int(y))
        hmon = _user32.MonitorFromPoint(pt, 2)  # MONITOR_DEFAULTTONEAREST
        mi = _MONITORINFO(cbSize=ctypes.sizeof(_MONITORINFO))
        if hmon and _user32.GetMonitorInfoW(hmon, ctypes.byref(mi)):
            r = mi.rcWork
            return (int(r.left), int(r.top), int(r.right), int(r.bottom))
    except Exception:
        pass
    return None

def _active_monitor_work_area():
    try:
        pt = wintypes.POINT()
        _user32.GetCursorPos(ctypes.byref(pt))
        area = _monitor_work_area_at(pt.x, pt.y)
        if area:
            return area
    except Exception:
        pass
    try:
        return (0, 0, int(root_window.winfo_screenwidth()),
                int(root_window.winfo_screenheight()))
    except Exception:
        return (0, 0, 1920, 1080)

try:
    _user32.SetThreadDpiAwarenessContext.restype = ctypes.c_void_p
    _user32.SetThreadDpiAwarenessContext.argtypes = [ctypes.c_void_p]
    _user32.SetThreadDpiAwarenessContext(
        _DPI_AWARE_CONTEXT)
except Exception:
    pass

APP_VERSION = "v2.3.19"
DONATE_URL = "https://your-donation-link.com"
PROJECT_URL = "https://proyarik.github.io/eyedim/"

# --- DEFAULTS / LOOK ---
DEFAULT_PRESET = (80, 10, 50)

THEMES = {
    "light": {
        "panel": "#f4f4f6", "text": "#222222", "muted": "#7a7a80",
        "btn": "#dcdce0", "btn_hover": "#d0d0d6", "border": "#c4c4cc",
        "track": "#cccccc", "icon": "#444444",
        "field_bg": "#ffffff", "field_fg": "#333333",
        "accent_hover": "#b06f0c", "accent_soft": "#efd29a",
        "accent_soft_hover": "#f6dfb8",
        "monitor_body": "#ffffff", "monitor_outline": "#b3b4bd",
        "monitor_screen": "#e3e4eb", "monitor_number": "#7c7d86",
        "monitor_active_screen": "#f5d7a4", "monitor_active_number": "#8f5206",
        "monitor_hover_screen": "#f9e8cd", "monitor_stand": "#b7b8c1",
        "link_inactive": "#9697a1", "link_soft": "#e3e4eb",
        "link_active_soft": "#f5d7a4", "link_hover_soft": "#f9e8cd",
        "moon": "#2f5fd0", "dark_title": False,
    },
    "dark": {
        "panel": "#1e1f23", "text": "#e8e9ee", "muted": "#9a9ca6",
        "btn": "#363941", "btn_hover": "#454952", "border": "#3b3d45",
        "track": "#4a4d56", "icon": "#c7c9d2",
        "field_bg": "#15161a", "field_fg": "#e8e9ee",
        "accent_hover": "#f0b14a", "accent_soft": "#4a3517",
        "accent_soft_hover": "#5a411d",
        "monitor_body": "#2b2d33", "monitor_outline": "#4a4d56",
        "monitor_screen": "#17181c", "monitor_number": "#b9bcc6",
        "monitor_active_screen": "#4a3210", "monitor_active_number": "#f0b14a",
        "monitor_hover_screen": "#3a2c18", "monitor_stand": "#5a5c66",
        "link_inactive": "#7f818b", "link_soft": "#2b2d33",
        "link_active_soft": "#4a3210", "link_hover_soft": "#3a2c18",
        "moon": "#7aa2ff", "dark_title": True,
    },
}

THEME = "light"
PANEL_BG = THEMES["light"]["panel"]
TEXT_COLOR = THEMES["light"]["text"]
MUTED_COLOR = THEMES["light"]["muted"]
BTN_BG = THEMES["light"]["btn"]
BTN_BG_HOVER = THEMES["light"]["btn_hover"]
BORDER_COLOR = THEMES["light"]["border"]
TRACK_COLOR = THEMES["light"]["track"]
ICON_COLOR = THEMES["light"]["icon"]
FIELD_BG = THEMES["light"]["field_bg"]
FIELD_FG = THEMES["light"]["field_fg"]
ACCENT_HOVER = THEMES["light"]["accent_hover"]
ACCENT_SOFT = THEMES["light"]["accent_soft"]
ACCENT_SOFT_HOVER = THEMES["light"]["accent_soft_hover"]
MONITOR_BODY = THEMES["light"]["monitor_body"]
MONITOR_OUTLINE = THEMES["light"]["monitor_outline"]
MONITOR_SCREEN = THEMES["light"]["monitor_screen"]
MONITOR_NUMBER = THEMES["light"]["monitor_number"]
MONITOR_ACTIVE_SCREEN = THEMES["light"]["monitor_active_screen"]
MONITOR_ACTIVE_NUMBER = THEMES["light"]["monitor_active_number"]
MONITOR_HOVER_SCREEN = THEMES["light"]["monitor_hover_screen"]
MONITOR_STAND = THEMES["light"]["monitor_stand"]
LINK_INACTIVE = THEMES["light"]["link_inactive"]
LINK_SOFT = THEMES["light"]["link_soft"]
LINK_ACTIVE_SOFT = THEMES["light"]["link_active_soft"]
LINK_HOVER_SOFT = THEMES["light"]["link_hover_soft"]
DARK_TITLE = False

def _apply_theme(name):
    global THEME, PANEL_BG, TEXT_COLOR, MUTED_COLOR, BTN_BG, BTN_BG_HOVER
    global BORDER_COLOR, TRACK_COLOR, ICON_COLOR, FIELD_BG, FIELD_FG
    global ACCENT_HOVER, ACCENT_SOFT, ACCENT_SOFT_HOVER
    global MONITOR_BODY, MONITOR_OUTLINE, MONITOR_SCREEN, MONITOR_NUMBER
    global MONITOR_ACTIVE_SCREEN, MONITOR_ACTIVE_NUMBER, MONITOR_HOVER_SCREEN
    global MONITOR_STAND, LINK_INACTIVE, LINK_SOFT, LINK_ACTIVE_SOFT
    global LINK_HOVER_SOFT, MOON_COLOR, DARK_TITLE
    if name not in THEMES:
        name = "light"
    THEME = name
    c = THEMES[name]
    PANEL_BG = c["panel"]
    TEXT_COLOR = c["text"]
    MUTED_COLOR = c["muted"]
    BTN_BG = c["btn"]
    BTN_BG_HOVER = c["btn_hover"]
    BORDER_COLOR = c["border"]
    TRACK_COLOR = c["track"]
    ICON_COLOR = c["icon"]
    FIELD_BG = c["field_bg"]
    FIELD_FG = c["field_fg"]
    ACCENT_HOVER = c["accent_hover"]
    ACCENT_SOFT = c["accent_soft"]
    ACCENT_SOFT_HOVER = c["accent_soft_hover"]
    MONITOR_BODY = c["monitor_body"]
    MONITOR_OUTLINE = c["monitor_outline"]
    MONITOR_SCREEN = c["monitor_screen"]
    MONITOR_NUMBER = c["monitor_number"]
    MONITOR_ACTIVE_SCREEN = c["monitor_active_screen"]
    MONITOR_ACTIVE_NUMBER = c["monitor_active_number"]
    MONITOR_HOVER_SCREEN = c["monitor_hover_screen"]
    MONITOR_STAND = c["monitor_stand"]
    LINK_INACTIVE = c["link_inactive"]
    LINK_SOFT = c["link_soft"]
    LINK_ACTIVE_SOFT = c["link_active_soft"]
    LINK_HOVER_SOFT = c["link_hover_soft"]
    MOON_COLOR = c["moon"]
    DARK_TITLE = c["dark_title"]

def _apply_dark_titlebar(hwnd):
    try:
        _dwmapi.DwmSetWindowAttribute(
            hwnd, DWMWA_USE_IMMERSIVE_DARK_MODE,
            ctypes.byref(ctypes.c_int(1 if DARK_TITLE else 0)),
            ctypes.sizeof(ctypes.c_int))
    except Exception:
        pass

def _apply_tk_theme_options():
    if root_window is None:
        return
    try:
        root_window.option_add("*Label.foreground", TEXT_COLOR)
        root_window.option_add("*Label.background", PANEL_BG)
        root_window.option_add("*Menu.background", PANEL_BG)
        root_window.option_add("*Menu.foreground", TEXT_COLOR)
        root_window.option_add("*Menu.activeBackground", BTN_BG_HOVER)
        root_window.option_add("*Menu.activeForeground", TEXT_COLOR)
    except Exception:
        pass

DEFAULT_ACCENT = "#d98a12"
SUN_COLOR = "#f2a93b"
MOON_COLOR = THEMES["light"]["moon"]
POPUP_W, POPUP_H = 316, 138
HEADER_H = 46
COLOR_HISTORY_MAX = 7

LANG = "en"

TRANSLATIONS = {
    "en": {
        "menu_settings": "Open Settings",
        "menu_about": "About Eyedim",
        "menu_panel_test": "Test Display Panel",
        "menu_autostart": "Run at Windows Startup",
        "menu_lang": "Language: English → Русский",
        "menu_theme_dark": "Theme: Light → Dark",
        "menu_theme_light": "Theme: Dark → Light",
        "menu_reset_dim": "Reset dimming",
        "menu_exit": "Exit",
        "dim": "Dim",
        "target_all": "All displays",
        "target_all_sub": "same settings for all",
        "target_mon": "Display {}",
        "pos_left": "left",
        "pos_right": "right",
        "pos_top": "top",
        "pos_bottom": "bottom",
        "mode_user": "Mode: User",
        "mode_default": "Mode: Default",
        "window_title": "Eyedim - Display Settings",
        "color_dialog_title": "Eyedim — Color",
        "color_recent": "Recent colors",
        "color_apply": "Apply",
        "color_eyedropper": "Pick color from screen",
        "color_cancel": "Cancel",
        "about_title": "About Eyedim",
        "about_desc": "Display control: brightness, night light, contrast, dimming, per-monitor settings, accent color, panel test.",
        "about_author": "Developer: proyarik",
        "about_site": "Website",
        "about_license": "Distributed under GNU GPLv3 terms.\nProvided AS IS, without any warranties.",
        "about_support": "Support the project:",
        "tooltip_format": "Eyedim — Brightness: {}% | Night Light: {}% | Contrast: {}%",
        "tooltip_format_short": "Eyedim — Brightness: {}% | Night Light: {}%",
        "tooltip_brightness": "Brightness",
        "tooltip_night_light": "Night light",
        "tooltip_dim_overlay": "Dim overlay",
        "tooltip_contrast": "Contrast",
        "test_hint": "{}/{} · {} · Click or Space: next · Right-click or ←: back · Esc: exit",
        "test_screens": ["Black", "White", "Red", "Green", "Blue", "Gray",
                         "Grid", "Fine grid", "Very fine grid", "Test card"]
    },
    "ru": {
        "target_all": "\u0412\u0441\u0435 \u043c\u043e\u043d\u0438\u0442\u043e\u0440\u044b",
        "target_all_sub": "\u043e\u0434\u043d\u0438 \u043d\u0430\u0441\u0442\u0440\u043e\u0439\u043a\u0438 \u0434\u043b\u044f \u0432\u0441\u0435\u0445",
        "target_mon": "\u041c\u043e\u043d\u0438\u0442\u043e\u0440 {}",
        "pos_left": "\u0441\u043b\u0435\u0432\u0430",
        "pos_right": "\u0441\u043f\u0440\u0430\u0432\u0430",
        "pos_top": "\u0441\u0432\u0435\u0440\u0445\u0443",
        "pos_bottom": "\u0441\u043d\u0438\u0437\u0443",
        "menu_settings": "Открыть настройки",
        "menu_about": "О программе Eyedim",
        "menu_panel_test": "Проверка матрицы",
        "menu_autostart": "Запускать при старте Windows",
        "menu_lang": "Язык: Русский → English",
        "menu_theme_dark": "Тема: Светлая → Тёмная",
        "menu_theme_light": "Тема: Тёмная → Светлая",
        "menu_reset_dim": "Сбросить затемнение",
        "menu_exit": "Выход",
        "dim": "Затемнение",
        "mode_user": "Режим: Пользователь",
        "mode_default": "Режим: По умолчанию",
        "window_title": "Eyedim - Настройки дисплея",
        "color_dialog_title": "Eyedim — Цвет",
        "color_recent": "Недавние цвета",
        "color_apply": "Применить",
        "color_eyedropper": "Взять цвет с экрана",
        "color_cancel": "Отмена",
        "about_title": "О программе Eyedim",
        "about_desc": "Управление дисплеем: яркость, ночной свет, контраст, затемнение, настройки для каждого монитора, акцентный цвет, тест матрицы.",
        "about_author": "Разработчик: proyarik",
        "about_site": "Сайт",
        "about_license": "Распространяется на условиях GNU GPLv3.\nПоставляется БЕЗ КАКИХ-ЛИБО ГАРАНТИЙ.",
        "about_support": "Поддержать проект:",
        "tooltip_format": "Eyedim — Яркость: {}% | Ночной свет: {}% | Контраст: {}%",
        "tooltip_format_short": "Eyedim — Яркость: {}% | Ночной свет: {}%",
        "tooltip_brightness": "Яркость",
        "tooltip_night_light": "Ночной свет",
        "tooltip_dim_overlay": "Затемнение (оверлей)",
        "tooltip_contrast": "Контрастность",
        "test_hint": "{}/{} · {} · Щелчок или пробел — дальше · Правая кнопка или ← — назад · Esc — выход",
        "test_screens": ["Чёрный", "Белый", "Красный", "Зелёный", "Синий", "Серый",
                         "Сетка", "Мелкая сетка", "Очень мелкая сетка", "Настроечная таблица"]
    }
}
def t(key):
    return TRANSLATIONS[LANG].get(key, key)

def _normalize_hex_color(val, fallback=DEFAULT_ACCENT):
    if isinstance(val, str):
        s = val.strip()
        if len(s) == 7 and s.startswith("#"):
            try:
                int(s[1:], 16)
                return s.lower()
            except ValueError:
                pass
    return fallback

def _hex_to_rgb(hex_color):
    h = _normalize_hex_color(hex_color).lstrip("#")
    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))

def _rgb_to_hex(r, g, b):
    return "#{:02x}{:02x}{:02x}".format(
        max(0, min(255, int(round(r)))),
        max(0, min(255, int(round(g)))),
        max(0, min(255, int(round(b)))),
    )

def _hsv_to_rgb(h, s, v):
    h = h % 360.0
    s = max(0.0, min(1.0, s))
    v = max(0.0, min(1.0, v))
    c = v * s
    x = c * (1.0 - abs((h / 60.0) % 2.0 - 1.0))
    m = v - c
    if h < 60:
        rp, gp, bp = c, x, 0.0
    elif h < 120:
        rp, gp, bp = x, c, 0.0
    elif h < 180:
        rp, gp, bp = 0.0, c, x
    elif h < 240:
        rp, gp, bp = 0.0, x, c
    elif h < 300:
        rp, gp, bp = x, 0.0, c
    else:
        rp, gp, bp = c, 0.0, x
    return ((rp + m) * 255.0, (gp + m) * 255.0, (bp + m) * 255.0)

def _rgb_to_hsv(r, g, b):
    rn, gn, bn = r / 255.0, g / 255.0, b / 255.0
    mx = max(rn, gn, bn)
    mn = min(rn, gn, bn)
    diff = mx - mn
    if diff == 0:
        h = 0.0
    elif mx == rn:
        h = (60.0 * ((gn - bn) / diff) + 360.0) % 360.0
    elif mx == gn:
        h = (60.0 * ((bn - rn) / diff) + 120.0) % 360.0
    else:
        h = (60.0 * ((rn - gn) / diff) + 240.0) % 360.0
    s = 0.0 if mx == 0 else diff / mx
    return (h, s, mx)

def _sanitize_history(raw_list, current_col):
    out = []
    seen = set()
    candidates = [current_col, DEFAULT_ACCENT]
    if isinstance(raw_list, list):
        candidates.extend(raw_list)
    for item in candidates:
        norm = _normalize_hex_color(item, "")
        if norm and norm not in seen:
            seen.add(norm)
            out.append(norm)
        if len(out) >= COLOR_HISTORY_MAX:
            break
    return out

CONFIG_DIR = os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~"), "Eyedim")
CONFIG_PATH = os.path.join(CONFIG_DIR, "config.json")
_config_lock = threading.Lock()
_monitor_lock = threading.RLock()
_display_io_lock = threading.Lock()
_exiting = False
_quit_lock = threading.Lock()

def load_config():
    try:
        with open(CONFIG_PATH, "r", encoding="utf-8-sig") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else None
    except FileNotFoundError:
        return None
    except Exception as exc:
        _tray_debug(f"load_config failed: {exc!r}")
        return None

def detect_system_language():
    try:
        lang_id = _kernel32.GetUserDefaultUILanguage()
        return "ru" if (lang_id & 0x3FF) == 0x19 else "en"
    except Exception:
        return "en"

def read_all_brightness():
    try:
        return [int(v) if v is not None else None for v in sbc.get_brightness()]
    except Exception:
        return []

def _monitor_interface_id(device_name):
    try:
        dev = win32api.EnumDisplayDevices(device_name, 0, 1)
        return dev.DeviceID or device_name
    except Exception:
        return device_name

def _monitor_friendly_name(device_name):
    try:
        dev = win32api.EnumDisplayDevices(device_name, 0, 0)
        name = (dev.DeviceString or "").strip()
        return name or device_name
    except Exception:
        return device_name

def _monitor_key(iface_id):
    return hashlib.sha1(iface_id.encode("utf-8", "ignore")).hexdigest()[:10]

def enumerate_monitors():
    monitors = []
    failures = []
    try:
        raw_monitors = win32api.EnumDisplayMonitors()
    except Exception as exc:
        raw_monitors = []
        _tray_debug(f"monitor enumeration failed: {exc!r}")
    # Handle each display independently: one broken monitor must not hide
    # the others from the app.
    for handle, _dc, rect in raw_monitors:
        try:
            info = win32api.GetMonitorInfo(handle.handle)
            device = info.get("Device", "")
            iface = _monitor_interface_id(device)
            monitors.append({
                "key": _monitor_key(iface),
                "iface": iface,
                "device": device,
                "name": _monitor_friendly_name(device),
                "rect": (int(rect[0]), int(rect[1]), int(rect[2]), int(rect[3])),
                "hmon": handle.handle,
                "primary": bool(info.get("Flags", 0) & 1),
            })
        except Exception as exc:
            failures.append(exc)
    if failures:
        _tray_debug(
            f"monitor enumeration: skipped {len(failures)} display(s): "
            f"{failures[0]!r}")
    if not monitors:
        try:
            w = _user32.GetSystemMetrics(0) or 1920
            h = _user32.GetSystemMetrics(1) or 1080
            monitors.append({
                "key": _monitor_key("primary"),
                "iface": "primary",
                "device": r"\\.\DISPLAY1",
                "name": "Display",
                "rect": (0, 0, w, h),
                "hmon": None,
                "primary": True,
            })
        except Exception:
            return []
    monitors.sort(key=lambda m: (0 if m["primary"] else 1, m["rect"][1], m["rect"][0]))
    for i, m in enumerate(monitors):
        m["index"] = i
    return monitors

def _assign_sbc_indices(monitors):
    try:
        infos = sbc.list_monitors_info()
    except Exception:
        infos = []
    if not isinstance(infos, list):
        infos = []
    used = set()

    def valid_info(pos, info):
        if not isinstance(info, dict):
            return None
        return pos

    for m in monitors:
        m["sbc_method"] = None
        iface = str(m.get("iface") or "")
        device = str(m.get("device") or "")
        haystack = iface + " " + device
        serial_matches = []
        for pos, info in enumerate(infos):
            if valid_info(pos, info) is None:
                continue
            serial = str(info.get("serial") or "").strip()
            uid = str(info.get("uid") or "").strip()
            serial_ok = len(serial) >= 4 and serial in haystack
            uid_ok = len(uid) >= 3 and ("UID" + uid) in haystack
            if serial_ok or uid_ok:
                serial_matches.append((pos, info))
        candidates = {}
        for pos, info in serial_matches:
            candidates[pos] = info
        if not candidates:
            for pos, info in enumerate(infos):
                if valid_info(pos, info) is None:
                    continue
                name = (info.get("name") or "").strip()
                model = (info.get("model") or "").strip()
                if not name:
                    continue
                name_ok = (name == m.get("name")
                           or (model and (model in m.get("name", "")
                                          or model.lower() in haystack.lower())))
                if not name_ok:
                    continue
                candidates[pos] = info
        if len(candidates) == 1:
            index, info = next(iter(candidates.items()))
            if index in used:
                m["sbc_index"] = None
                _tray_debug(f"sbc: duplicate index {index} for {m.get('name')!r}")
            else:
                m["sbc_index"] = index
                used.add(index)
                name = (info.get("name") or "").strip()
                if name and name != "Generic PnP Monitor":
                    m["name"] = name
                m["sbc_method"] = str(info.get("method") or "")
        elif len(candidates) > 1:
            m["sbc_index"] = None
            _tray_debug(f"sbc: ambiguous mapping for {m.get('name')} ({len(candidates)} candidates)")
        elif len(monitors) == 1 and len(infos) == 1:
            m["sbc_index"] = 0
            used.add(0)
        else:
            m["sbc_index"] = None
            _tray_debug(f"sbc: no reliable mapping for {m.get('name')!r} iface={iface!r}")

def _sbc_index(m):
    if not m:
        return None
    index = m.get("sbc_index")
    return index if isinstance(index, int) and index >= 0 else None

_cfg = load_config()
_first_run = _cfg is None
if _first_run:
    _cfg = {}

LANG = _cfg.get("lang") if _cfg.get("lang") in TRANSLATIONS else detect_system_language()
THEME = _cfg.get("theme") if _cfg.get("theme") in THEMES else "light"
if "--dark" in sys.argv:
    THEME = "dark"
_apply_theme(THEME)
accent_color = _normalize_hex_color(_cfg.get("accent_color"), DEFAULT_ACCENT)
color_history = _sanitize_history(_cfg.get("color_history"), accent_color)

_all = _cfg.get("all")
if not (isinstance(_all, (list, tuple)) and len(_all) == 3):
    _all = _cfg.get("user")
if not (isinstance(_all, (list, tuple)) and len(_all) == 3):
    _all = DEFAULT_PRESET
all_values = [_clamp(v, d) for v, d in zip(_all, DEFAULT_PRESET)]

MONITORS = enumerate_monitors()
_assign_sbc_indices(MONITORS)
MONITOR_BY_KEY = {m["key"]: m for m in MONITORS}

_saved_monitors = _cfg.get("monitors")
if not isinstance(_saved_monitors, dict):
    _saved_monitors = {}
monitor_values = {}
for _m in MONITORS:
    _rec = _saved_monitors.get(_m["key"])
    _vals = _rec.get("values") if isinstance(_rec, dict) else None
    if not (isinstance(_vals, (list, tuple)) and len(_vals) == 3):
        _vals = all_values
    monitor_values[_m["key"]] = [_clamp(v, d) for v, d in zip(_vals, DEFAULT_PRESET)]

target = _cfg.get("target")
if target not in monitor_values:
    target = "all"

dim_all = _clamp(_cfg.get("dim_all", 0), 0)
_dim_saved = _cfg.get("dim_monitors")
if not isinstance(_dim_saved, dict):
    _dim_saved = {}
dim_values = {}
for _m in MONITORS:
    dim_values[_m["key"]] = _clamp(_dim_saved.get(_m["key"], dim_all), 0)

preset_active = False
preset_snapshot = None
show_contrast = bool(_cfg.get("show_contrast", False))

def target_values():
    if target == "all":
        if not monitor_values:
            return all_values
        return [max(vals[i] for vals in monitor_values.values()) for i in range(3)]
    return monitor_values[target]

def values_are_mixed(pos):
    if target != "all" or len(monitor_values) < 2:
        return False
    return len({vals[pos] for vals in monitor_values.values()}) > 1

def dim_is_mixed():
    if target != "all" or len(dim_values) < 2:
        return False
    return len(set(dim_values.values())) > 1

def target_dim():
    if target == "all":
        return max(dim_values.values()) if dim_values else 0
    return dim_values.get(target, 0)

def effective_contrast():
    return current_contrast if show_contrast else 50

def popup_height():
    return POPUP_H + HEADER_H + (24 if show_contrast else 0)

current_brightness, current_night_light, current_contrast = target_values()
current_dim = target_dim()

_orig = _cfg.get("original_brightness")
_saved_last_applied = _cfg.get("last_applied_brightness")
if not isinstance(_saved_last_applied, dict):
    _saved_last_applied = {}
_clean_start = bool(_cfg.get("clean_exit", True))
try:
    _raw_now = read_all_brightness()
except Exception:
    _raw_now = []

def _raw_brightness_for(m):
    idx = _sbc_index(m)
    return _raw_now[idx] if idx is not None and idx < len(_raw_now) else None

original_brightness = {}
last_applied_brightness = {}
for _m in MONITORS:
    _key = _m["key"]
    _cur = _raw_brightness_for(_m)
    if isinstance(_orig, dict):
        _saved_orig = _orig.get(_key)
    elif isinstance(_orig, list):
        _idx = _sbc_index(_m)
        _saved_orig = _orig[_idx] if _idx is not None and _idx < len(_orig) else None
    else:
        _saved_orig = None
    if _first_run or _clean_start:
        _orig_val = _cur
    else:
        _last = _saved_last_applied.get(_key)
        if _cur is None:
            _orig_val = _saved_orig
        elif _last is not None and _cur == _last:
            _orig_val = _saved_orig
        else:
            _orig_val = _cur
    original_brightness[_key] = _valid_original_brightness(_orig_val)
    last_applied_brightness[_key] = (
        _cur if isinstance(_cur, int) else _valid_original_brightness(_saved_last_applied.get(_key)))

_reapply_timer = None
_watcher_hwnd = None
_power_notify_handle = None
_wts_notified = False
_hotkey_registered = False
mode_btn_redraw_ref = None
palette_btn_redraw_ref = None
color_picker_window = None
_picking_color = False

def save_config(clean_exit=False):
    if _exiting and not clean_exit:
        return
    with _monitor_lock:
        monitor_values_snapshot = {key: list(vals) for key, vals in monitor_values.items()}
        monitor_by_key_snapshot = dict(MONITOR_BY_KEY)
        dim_values_snapshot = dict(dim_values)
        original_snapshot = dict(original_brightness)
        last_applied_snapshot = dict(last_applied_brightness)
        target_snapshot = target
        all_snapshot = list(all_values)
        dim_all_snapshot = int(dim_all)
        preset_active_snapshot = bool(preset_active)
        show_contrast_snapshot = bool(show_contrast)
    data = {
        "mode": "default" if preset_active_snapshot else "user",
        "target": target_snapshot,
        "all": all_snapshot,
        "user": list(all_snapshot),
        "monitors": {
            key: {"name": monitor_by_key_snapshot.get(key, {}).get("name", ""),
                  "values": list(vals)}
            for key, vals in monitor_values_snapshot.items()
        },
        "lang": LANG,
        "theme": THEME,
        "accent_color": accent_color,
        "color_history": color_history,
        "show_contrast": show_contrast_snapshot,
        "dim_all": dim_all_snapshot,
        "dim_monitors": {key: int(val) for key, val in dim_values_snapshot.items()},
        "original_brightness": original_snapshot,
        "last_applied_brightness": last_applied_snapshot,
        "clean_exit": clean_exit,
    }
    last_error = None
    for attempt in range(2):
        try:
            with _config_lock:
                os.makedirs(CONFIG_DIR, exist_ok=True)
                tmp = CONFIG_PATH + ".tmp"
                with open(tmp, "w", encoding="utf-8") as f:
                    json.dump(data, f, indent=2)
                os.replace(tmp, CONFIG_PATH)
            return True
        except Exception as exc:
            last_error = exc
            if attempt == 0:
                time.sleep(0.1)
    _tray_debug(f"save_config failed: {last_error!r}")
    return False

SAVE_DELAY = 0.5
_save_requested = threading.Event()

def _save_worker():
    while True:
        _save_requested.wait()
        while True:
            _save_requested.clear()
            time.sleep(SAVE_DELAY)
            if not _save_requested.is_set():
                break
        save_config()

threading.Thread(target=_save_worker, daemon=True).start()

def schedule_save():
    _save_requested.set()

popup_window = None
about_window = None
test_launcher_window = None
_tray_icon_added = None
_popup_close_job = None
_popup_watch_job = None
_mouse_watch_job = None
_mouse_watch_armed = False
_mouse_was_down = False
_color_focus_job = None
_color_opened_at = 0.0
_popup_opened_at = 0.0
_last_popup_close_at = 0.0
panel_test_windows = []
_panel_test_hint_job = None
tray_icon_ref = None
brightness_slider_ref = None
night_slider_ref = None
contrast_slider_ref = None
dim_slider_ref = None
brightness_label_ref = None
night_label_ref = None
contrast_label_ref = None
dim_label_ref = None

startup_registry_key = r"Software\Microsoft\Windows\CurrentVersion\Run"
app_name = "Eyedim"

root_window = None
_root_ready = threading.Event()
_root_error = None

def tk_thread_main():
    global root_window, _root_error
    try:
        _user32.SetThreadDpiAwarenessContext.restype = ctypes.c_void_p
        _user32.SetThreadDpiAwarenessContext.argtypes = [ctypes.c_void_p]
        _user32.SetThreadDpiAwarenessContext(
            _DPI_AWARE_CONTEXT)
    except Exception:
        pass

    try:
        root = tk.Tk()
        root_window = root
        root.withdraw()
        try:
            root.iconbitmap(_resource_path("icon.ico"))
        except Exception:
            pass
        try:
            _apply_tk_theme_options()
        except Exception as exc:
            _tray_debug(f"tk theme options failed: {exc}")

        for name in ("TkDefaultFont", "TkTextFont", "TkMenuFont", "TkHeadingFont",
                     "TkCaptionFont", "TkSmallCaptionFont", "TkIconFont", "TkTooltipFont"):
            try:
                f = tkfont.nametofont(name)
                f.configure(family="Segoe UI", size=9)
            except Exception:
                pass
    except Exception as exc:
        _root_error = exc
        root_window = None
        try:
            if 'root' in locals() and root is not None:
                root.destroy()
        except Exception:
            pass
    finally:
        _root_ready.set()

    if root_window is not None:
        try:
            root_window.mainloop()
        except Exception as exc:
            _tray_debug(f"tk mainloop failed: {exc}")

threading.Thread(target=tk_thread_main, daemon=True).start()
if not _root_ready.wait(10) or root_window is None:
    message = (f"Eyedim could not initialize the interface.\n\n{_root_error}"
               if _root_error is not None else
               "Eyedim could not initialize the interface (timeout).")
    _tray_debug(message)
    try:
        _user32.MessageBoxW(0, message, "Eyedim", 0x10)
    except Exception:
        pass
    sys.exit(1)

def ui_call(fn, *args, **kwargs):
    if root_window is None:
        return
    root_window.after(0, lambda: fn(*args, **kwargs))

def _fade_in_window(win, duration_ms=150):
    try:
        win.attributes("-alpha", 0.0)
    except Exception:
        return
    started = time.monotonic()

    def step():
        try:
            if not win.winfo_exists():
                return
            p = min(1.0, (time.monotonic() - started) / max(0.001, duration_ms / 1000.0))
            win.attributes("-alpha", 1.0 - (1.0 - p) ** 3)
            if p < 1.0:
                win.after(16, step)
        except Exception:
            pass

    win.after(0, step)

_tooltip_window = None
_tooltip_job = None

def _hide_tooltip(event=None):
    global _tooltip_window, _tooltip_job
    if _tooltip_job is not None:
        try:
            root_window.after_cancel(_tooltip_job)
        except Exception:
            pass
        _tooltip_job = None
    if _tooltip_window is not None:
        try:
            _tooltip_window.destroy()
        except Exception:
            pass
        _tooltip_window = None

def _show_tooltip(text, x_root, y_root):
    global _tooltip_window
    _hide_tooltip()
    if root_window is None:
        return
    win = tk.Toplevel(root_window)
    _tooltip_window = win
    win.overrideredirect(True)
    win.attributes("-topmost", True)
    win.configure(bg=BORDER_COLOR)
    label = tk.Label(win, text=text, font=("Segoe UI", 8),
                     fg=TEXT_COLOR, bg=PANEL_BG, padx=7, pady=3)
    label.pack(padx=1, pady=1)
    win.update_idletasks()
    try:
        hwnd = _dim_root_hwnd(win) or win.winfo_id()
        GWL_EXSTYLE = -20
        WS_EX_TOOLWINDOW = 0x00000080
        WS_EX_NOACTIVATE = 0x08000000
        hwnd_value = wintypes.HWND(int(hwnd))
        get_long = _GetWindowLong or _user32.GetWindowLongW
        set_long = _SetWindowLong or _user32.SetWindowLongW
        ex = get_long(hwnd_value, GWL_EXSTYLE)
        set_long(hwnd_value, GWL_EXSTYLE, ex | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE)
        _user32.SetWindowPos(
            hwnd_value, HWND_TOPMOST, 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0010)
    except Exception:
        pass
    ww = win.winfo_reqwidth()
    wh = win.winfo_reqheight()
    sw = win.winfo_screenwidth()
    sh = win.winfo_screenheight()
    x = min(max(4, x_root + 10), max(4, sw - ww - 4))
    y = y_root + 20
    if y + wh > sh - 4:
        y = y_root - wh - 12
    win.geometry(f"+{x}+{y}")
    win.deiconify()

def _attach_tooltip(widget, text):
    def enter(event):
        global _tooltip_job
        _hide_tooltip()
        if not text:
            return
        _tooltip_job = widget.after(
            420, lambda: _show_tooltip(text, event.x_root, event.y_root))
    widget.bind("<Enter>", enter, add="+")
    widget.bind("<Leave>", _hide_tooltip, add="+")
    widget.bind("<ButtonPress>", _hide_tooltip, add="+")

def _ui_scale():
    try:
        return max(1.0, root_window.winfo_fpixels("1i") / 96.0)
    except Exception:
        return 1.0

_ui_photo_cache = OrderedDict()
_ui_transient_cache = OrderedDict()
_UI_CACHE_MAX = 512
_UI_TRANSIENT_MAX = 32

def _is_transient_photo_key(key):
    if not isinstance(key, tuple) or not key:
        return False
    if key[0] in ("mon", "thumb", "link"):
        return True
    try:
        return accent_color in key[1:]
    except Exception:
        return False

def _ui_photo(key, w, h, paint, supersample=4):
    cache = _ui_transient_cache if _is_transient_photo_key(key) else _ui_photo_cache
    cached = cache.get(key)
    if cached is not None:
        cache.move_to_end(key)
        return cached
    w = max(1, int(round(w)))
    h = max(1, int(round(h)))
    img = Image.new("RGBA", (w * supersample, h * supersample), (0, 0, 0, 0))
    paint(ImageDraw.Draw(img), supersample)
    img = img.resize((w, h), Image.Resampling.BOX)
    from PIL import ImageTk
    photo = ImageTk.PhotoImage(img)
    cache[key] = photo
    limit = _UI_TRANSIENT_MAX if cache is _ui_transient_cache else _UI_CACHE_MAX
    if len(cache) > limit:
        cache.popitem(last=False)
    return photo

def _ui_font(size, bold=True):
    names = ("segoeuib.ttf", "seguisb.ttf", "arialbd.ttf") if bold else \
            ("segoeui.ttf", "arial.ttf")
    px = max(6, int(round(size)))
    for name in names:
        try:
            return ImageFont.truetype(name, px)
        except Exception:
            continue
    return ImageFont.load_default()

def _ui_clear_photo_cache():
    _ui_photo_cache.clear()
    _ui_transient_cache.clear()
    try:
        _spectrum_photo_cache.clear()
        _eyedropper_icon_cache.clear()
    except NameError:
        pass

_feather_photo_cache = {}

def _resource_path(rel):
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, rel)

def _feather_photo(size, color=None):
    from PIL import ImageColor
    size = max(8, int(round(size)))
    color = color or ICON_COLOR
    key = ("feather", size, color)
    cached = _feather_photo_cache.get(key)
    if cached is not None:
        return cached
    try:
        glyph = Image.open(_resource_path(os.path.join("assets", "feather.png"))).convert("RGBA")
        glyph = glyph.resize((size, size), Image.Resampling.LANCZOS)
        alpha = glyph.getchannel("A")
        tint = Image.new("RGBA", (size, size), ImageColor.getrgb(color) + (255,))
        tint.putalpha(alpha)
        from PIL import ImageTk
        photo = ImageTk.PhotoImage(tint)
        _feather_photo_cache[key] = photo
        return photo
    except Exception:
        return None

def is_autostart_enabled():
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, startup_registry_key, 0,
                            winreg.KEY_READ) as key:
            winreg.QueryValueEx(key, app_name)
        return True
    except Exception:
        return False

def toggle_autostart(icon, item):
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, startup_registry_key, 0,
                            winreg.KEY_SET_VALUE) as key:
            if is_autostart_enabled():
                winreg.DeleteValue(key, app_name)
            else:
                if getattr(sys, 'frozen', False):
                    app_path = f'"{sys.executable}"'
                else:
                    app_path = f'"{sys.executable}" "{os.path.abspath(__file__)}"'
                winreg.SetValueEx(key, app_name, 0, winreg.REG_SZ, app_path)
    except Exception as e:
        print(f"Autostart error: {e}")
    icon.update_menu()

def toggle_language(icon, item):
    global LANG
    LANG = "ru" if LANG == "en" else "en"
    schedule_save()
    update_tray_icon()
    icon.update_menu()
    ui_call(rebuild_open_windows)

def toggle_theme(icon, item):
    global THEME
    THEME = "dark" if THEME == "light" else "light"
    schedule_save()
    try:
        icon.update_menu()
    except Exception:
        pass
    ui_call(_apply_theme_and_rebuild)

def _apply_theme_and_rebuild():
    _hide_tooltip()
    _apply_theme(THEME)
    _apply_tk_theme_options()
    _ui_clear_photo_cache()
    rebuild_open_windows()
    if test_launcher_window is not None:
        _refresh_test_launcher()

def reset_dim_action(icon, item):
    ui_call(_reset_dim)

def rebuild_open_windows():
    global _last_popup_close_at
    popup_was_open = (popup_window is not None) or _has_orphan_popup()
    about_was_open = about_window is not None
    picker_was_open = color_picker_window is not None

    close_color_picker()
    close_popup()
    _destroy_orphan_popups()
    close_about()

    if about_was_open:
        _show_about_ui()
    if popup_was_open:
        # This is an explicit rebuild, not a user toggle: bypass the
        # anti-double-click debounce and recreate the window immediately.
        _last_popup_close_at = 0.0
        _show_popup_ui()
    if picker_was_open:
        _show_color_picker_ui()

_tray_last_icon_key = None
_tray_last_title = None

def update_tray_icon():
    global _tray_last_icon_key, _tray_last_title
    if not tray_icon_ref:
        return
    icon_key = (current_brightness, accent_color)
    if icon_key != _tray_last_icon_key:
        tray_icon_ref.icon = create_text_icon(current_brightness)
        _tray_last_icon_key = icon_key
    b_val = current_brightness
    nl_val = current_night_light
    c_val = current_contrast
    if values_are_mixed(0):
        b_val = f"≈{b_val}"
    if values_are_mixed(1):
        nl_val = f"≈{nl_val}"
    if values_are_mixed(2):
        c_val = f"≈{c_val}"
    if show_contrast:
        title = TRANSLATIONS[LANG]["tooltip_format"].format(b_val, nl_val, c_val)
    else:
        title = TRANSLATIONS[LANG]["tooltip_format_short"].format(b_val, nl_val)
    if target != "all":
        name = (MONITOR_BY_KEY.get(target) or {}).get("name") or ""
        if name:
            title = f"{name} · {title}"
    if current_dim > 0:
        d_val = f"≈{current_dim}" if dim_is_mixed() else f"{current_dim}"
        title = f"{title} | {t('dim')}: {d_val}%"
    if title != _tray_last_title:
        tray_icon_ref.title = title
        _tray_last_title = title

def _push_color_to_history(hex_color):
    global color_history
    norm = _normalize_hex_color(hex_color, "")
    if not norm:
        return
    updated = [norm] + [c for c in color_history if c != norm]
    color_history = updated[:COLOR_HISTORY_MAX]

def set_accent_color(new_hex, record_history=True, persist=True):
    global accent_color
    normalized = _normalize_hex_color(new_hex, "")
    if not normalized:
        return
    changed = normalized != accent_color
    accent_color = normalized
    try:
        for _w in _monitor_outline_wins:
            _w.configure(bg=normalized)
    except Exception:
        pass
    if record_history:
        _push_color_to_history(normalized)
    if changed or record_history:
        update_tray_icon()
        for sl in (brightness_slider_ref, night_slider_ref, contrast_slider_ref, dim_slider_ref):
            if sl is not None:
                sl.draw()
        if palette_btn_redraw_ref:
            palette_btn_redraw_ref()
        if _popup_icons_ref:
            _popup_icons_ref()
        if persist:
            schedule_save()

def update_popup_labels_and_sliders():
    global brightness_slider_ref, night_slider_ref, contrast_slider_ref
    global brightness_label_ref, night_label_ref, contrast_label_ref
    global dim_slider_ref, dim_label_ref
    if brightness_slider_ref:
        brightness_slider_ref.set(current_brightness, update_command=False)
    if night_slider_ref:
        night_slider_ref.set(current_night_light, update_command=False)
    if contrast_slider_ref:
        contrast_slider_ref.set(current_contrast, update_command=False)
    if dim_slider_ref:
        dim_slider_ref.set(current_dim, update_command=False)

    if brightness_label_ref:
        text = f"{current_brightness}"
        if values_are_mixed(0):
            text = "≈" + text
        brightness_label_ref.config(text=text)
    if night_label_ref:
        text = f"{current_night_light}"
        if values_are_mixed(1):
            text = "≈" + text
        night_label_ref.config(text=text)
    if contrast_label_ref:
        text = f"{current_contrast}"
        if values_are_mixed(2):
            text = "≈" + text
        contrast_label_ref.config(text=text)
    if dim_label_ref:
        text = f"{current_dim}"
        if dim_is_mixed():
            text = "≈" + text
        dim_label_ref.config(text=text)
    if mode_btn_redraw_ref:
        mode_btn_redraw_ref()
    if palette_btn_redraw_ref:
        palette_btn_redraw_ref()

def apply_gamma_values(values):
    """values: {monitor_key: (night_light, contrast)}"""
    with _monitor_lock:
        monitors_snapshot = list(MONITORS)
    for m in monitors_snapshot:
        pair = values.get(m["key"])
        if pair is None:
            continue
        hdc = None
        try:
            try:
                hdc = win32gui.CreateDC("DISPLAY", m["device"], None)
            except Exception:
                hdc = None
            if not hdc:
                # Compatibility fallback for systems/drivers where only the
                # legacy call form returns a usable display DC.
                try:
                    hdc = win32gui.CreateDC(m["device"], m["device"], None)
                except Exception:
                    hdc = None
            if not hdc:
                _gamma_fail_once(m["key"], "CreateDC returned NULL")
                continue
            ramp_bytes = build_gamma_ramp(int(round(pair[0])), int(round(pair[1])))
            ramp = (ctypes.c_ushort * 768).from_buffer_copy(ramp_bytes)
            if not _gdi32.SetDeviceGammaRamp(int(hdc), ramp):
                _gamma_fail_once(
                    m["key"],
                    "SetDeviceGammaRamp failed err="
                    f"{ctypes.get_last_error()}")
        except Exception as exc:
            _gamma_fail_once(m["key"], f"gamma error: {exc}")
        finally:
            if hdc:
                try:
                    win32gui.DeleteDC(hdc)
                except Exception:
                    pass

_gamma_logged = set()

def _gamma_fail_once(key, message):
    if key in _gamma_logged:
        return
    _gamma_logged.add(key)
    try:
        _tray_debug(f"gamma {key}: {message}")
    except Exception:
        pass

def apply_gamma_direct(nl, c):
    apply_gamma_values({key: (nl, c) for key in monitor_values})

GAMMA_FADE_FULL = 0.6
GAMMA_FRAME = 1.0 / 40
GAMMA_INSTANT_DELTA = 2
_shutting_down = threading.Event()

gamma_lock = threading.Lock()
gamma_dirty = threading.Event()
_gamma = {
    "force": True,
    "restore_due": None,
    "restore_last": None,
}
_gamma_states = {}

def request_gamma_update(nl=None, c=None, instant=False, all_monitors=False):
    now = time.monotonic()
    with _monitor_lock:
        monitor_items = {key: tuple(vals) for key, vals in monitor_values.items()}
    # Every monitor keeps its own night light/contrast pair; nl/c are
    # overrides for the targeted monitors only.
    desired_pairs = gamma_pairs_for_monitors(
        monitor_items, target, show_contrast,
        nl=nl, c=c, all_monitors=all_monitors)
    with gamma_lock:
        for key, desired in desired_pairs.items():
            state = _gamma_states.get(key)
            cur = _gamma_state_value(state, now) if state else desired
            if state is not None and state["to"] == desired:
                if instant:
                    state["from"] = desired
                    state["to"] = desired
                    state["t0"] = now
                    state["dur"] = 0.0
                continue
            dist = max(abs(desired[0] - cur[0]), abs(desired[1] - cur[1]))
            _gamma_states[key] = {
                "from": cur,
                "to": desired,
                "t0": now,
                "dur": 0.0 if (instant or dist <= GAMMA_INSTANT_DELTA)
                       else GAMMA_FADE_FULL * min(1.0, dist / 100.0),
            }
        for key in list(_gamma_states):
            if key not in monitor_items:
                _gamma_states.pop(key, None)
        if instant:
            _gamma["force"] = True
    gamma_dirty.set()

def restore_gamma_for_all_monitors(instant=False):
    """Re-apply the stored per-monitor gamma pair to every display."""
    request_gamma_update(instant=instant, all_monitors=True)

def request_gamma_static(instant=True):
    restore_gamma_for_all_monitors(instant=instant)

def schedule_gamma_restore(delay):
    when = time.monotonic() + delay
    with gamma_lock:
        if _gamma["restore_due"] is None:
            _gamma["restore_due"] = when
        _gamma["restore_last"] = when
    gamma_dirty.set()

def gamma_worker():
    observed = None
    while True:
        now = time.monotonic()
        with _monitor_lock:
            monitor_items = {key: tuple(vals) for key, vals in monitor_values.items()}
        with gamma_lock:
            values = {}
            fading = False
            for key, vals in monitor_items.items():
                state = _gamma_states.get(key)
                if state is not None:
                    values[key] = _gamma_state_value(state, now)
                    if state["dur"] > 0 and now < state["t0"] + state["dur"]:
                        fading = True
                else:
                    values[key] = monitor_gamma_pair(vals, show_contrast)
            force = _gamma["force"]
            _gamma["force"] = False
            due = _gamma["restore_due"]
            if due is not None and now >= due:
                force = True
                last = _gamma["restore_last"]
                _gamma["restore_due"] = last if last > due else None
                due = _gamma["restore_due"]

        signature = tuple(sorted(
            (key, int(round(pair[0])), int(round(pair[1])))
            for key, pair in values.items()))
        if not _shutting_down.is_set() and (force or signature != observed):
            apply_gamma_values(values)
            observed = signature

        timeout = GAMMA_FRAME if fading else None
        if due is not None:
            left = max(0.0, due - time.monotonic())
            timeout = left if timeout is None else min(timeout, left)
        gamma_dirty.wait(timeout)
        gamma_dirty.clear()

threading.Thread(target=gamma_worker, daemon=True).start()

VCP_BRIGHTNESS = 0x10

class _PHYSICAL_MONITOR(ctypes.Structure):
    _fields_ = [("handle", wintypes.HANDLE), ("description", wintypes.WCHAR * 128)]

def _init_dxva2():
    """Define 64-bit safe DXVA2 prototypes once, before any DDC/CI use."""
    if _dxva2 is None:
        return
    try:
        dxva2 = _dxva2
        dxva2.GetNumberOfPhysicalMonitorsFromHMONITOR.argtypes = [
            wintypes.HMONITOR, ctypes.POINTER(wintypes.DWORD)]
        dxva2.GetNumberOfPhysicalMonitorsFromHMONITOR.restype = wintypes.BOOL
        dxva2.GetPhysicalMonitorsFromHMONITOR.argtypes = [
            wintypes.HMONITOR, wintypes.DWORD,
            ctypes.POINTER(_PHYSICAL_MONITOR)]
        dxva2.GetPhysicalMonitorsFromHMONITOR.restype = wintypes.BOOL
        dxva2.SetVCPFeature.argtypes = [
            wintypes.HANDLE, wintypes.BYTE, wintypes.DWORD]
        dxva2.SetVCPFeature.restype = wintypes.BOOL
        dxva2.DestroyPhysicalMonitor.argtypes = [wintypes.HANDLE]
        dxva2.DestroyPhysicalMonitor.restype = wintypes.BOOL
    except Exception as exc:
        _tray_debug(f"dxva2 prototypes failed: {exc!r}")

_init_dxva2()

_vcp_failures = 0
VCP_MAX_FAILURES = 2

class _VcpWriter:
    def __init__(self, handle, on_fail):
        self.handle = handle
        self.on_fail = on_fail
        self.value = None
        self.written = None
        self.alive = True
        self.event = threading.Event()
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()

    def post(self, value):
        self.value = value
        self.event.set()

    def close(self):
        self.alive = False
        self.event.set()

    def _run(self):
        dxva2 = _dxva2
        if dxva2 is None:
            self.on_fail()
            return
        try:
            while True:
                self.event.wait()
                self.event.clear()
                if not self.alive:
                    return
                v = self.value
                if v is None or v == self.written:
                    continue
                for _ in range(3):
                    with _display_io_lock:
                        ok = dxva2.SetVCPFeature(self.handle, VCP_BRIGHTNESS, v)
                    if ok:
                        self.written = v
                        schedule_gamma_restore(GAMMA_RESTORE_DELAY)
                        break
                    time.sleep(0.02)
                else:
                    self.on_fail()
                    return
        finally:
            try:
                dxva2.DestroyPhysicalMonitor(self.handle)
            except Exception:
                pass

def _open_vcp_writers(on_fail):
    if _vcp_failures >= VCP_MAX_FAILURES or _dxva2 is None:
        return None
    handles = []
    try:
        dxva2 = _dxva2
        mapping = []
        with _monitor_lock:
            monitors_snapshot = list(MONITORS)
        expected = [m for m in monitors_snapshot
                    if "VCP" in str(m.get("sbc_method") or "")]
        for m in expected:
            hmon = wintypes.HMONITOR(m.get("hmon"))
            count = wintypes.DWORD()
            if not m.get("hmon") or not dxva2.GetNumberOfPhysicalMonitorsFromHMONITOR(
                    hmon, ctypes.byref(count)):
                raise OSError("GetNumberOfPhysicalMonitorsFromHMONITOR failed")
            if count.value != 1:
                raise OSError("unsupported physical monitor count")
            arr = (_PHYSICAL_MONITOR * 1)()
            if not dxva2.GetPhysicalMonitorsFromHMONITOR(hmon, 1, arr):
                raise OSError("GetPhysicalMonitorsFromHMONITOR failed")
            handles.append(arr[0].handle)
            mapping.append((m["key"], arr[0].handle))
        if not mapping:
            return None
        if len(mapping) != len(expected):
            raise OSError("monitor count mismatch")
        return {key: _VcpWriter(handle, on_fail) for key, handle in mapping}
    except Exception:
        for h in handles:
            try:
                _dxva2.DestroyPhysicalMonitor(h)
            except Exception:
                pass
        return None

def _close_vcp_writers(writers):
    for w in (writers or {}).values():
        w.close()
    for w in (writers or {}).values():
        w.thread.join(0.3)

brightness_dirty = threading.Event()
BRIGHTNESS_SPRING_DDC = 3.5
BRIGHTNESS_SPRING_FAST = 7.0
BRIGHTNESS_FRAME = 1.0 / 40
GAMMA_RESTORE_DELAY = 0.12
MAX_BRIGHTNESS_RETRIES = 3
_brightness_force = True
desired_values = {key: vals[0] for key, vals in monitor_values.items()}

def sync_desired_values():
    with _monitor_lock:
        for key in list(desired_values):
            if key not in monitor_values:
                desired_values.pop(key, None)
        for key in monitor_values:
            desired_values[key] = monitor_values[key][0]

def _desired_snapshot():
    with _monitor_lock:
        return (dict(desired_values), dict(MONITOR_BY_KEY))

def _mark_applied(key, value):
    with _monitor_lock:
        last_applied_brightness[key] = int(value)

def brightness_worker():
    global _vcp_failures, _brightness_force
    fail_streak = 0
    pos = {}
    vel = {}
    last = {}
    last_time = 0.0
    writers = None
    vcp_broken = threading.Event()

    def on_vcp_fail():
        vcp_broken.set()
        brightness_dirty.set()

    def schedule_retry():
        nonlocal fail_streak
        if fail_streak < MAX_BRIGHTNESS_RETRIES:
            fail_streak += 1
            tm = threading.Timer(0.6 * fail_streak,
                                 lambda: enqueue_brightness(None, force=True))
            tm.daemon = True
            tm.start()

    def apply_hard():
        nonlocal writers, fail_streak, last_time
        _close_vcp_writers(writers)
        writers = None
        sync_desired_values()
        with _monitor_lock:
            items = [(key, val, _sbc_index(MONITOR_BY_KEY.get(key)))
                     for key, val in desired_values.items()
                     if MONITOR_BY_KEY.get(key) is not None]
        for key, val, idx in items:
            if _shutting_down.is_set():
                return False
            if idx is None:
                continue
            try:
                with _display_io_lock:
                    sbc.set_brightness(int(val), display=idx)
            except Exception:
                schedule_retry()
                return False
            last[key] = int(val)
            pos[key] = float(val)
            vel[key] = 0.0
            _mark_applied(key, int(val))
        fail_streak = 0
        last_time = time.monotonic()
        schedule_gamma_restore(GAMMA_RESTORE_DELAY)
        writers = _open_vcp_writers(on_vcp_fail)
        return True

    try:
        while not _shutting_down.is_set():
            if _brightness_force:
                _brightness_force = False
                if not apply_hard():
                    _shutting_down.wait(0.5)
                    continue
            if vcp_broken.is_set():
                vcp_broken.clear()
                _vcp_failures += 1
                _close_vcp_writers(writers)
                writers = None
                _brightness_force = True
                continue

            desired_snapshot, monitor_snapshot = _desired_snapshot()
            active = [key for key, val in desired_snapshot.items()
                      if key not in last or abs(pos.get(key, -1.0) - val) > 0.001]
            if not writers and not active:
                brightness_dirty.wait(0.25)
                brightness_dirty.clear()
                continue

            now = time.monotonic()
            dt = max(1e-3, min(0.05, now - last_time)) if last_time else BRIGHTNESS_FRAME
            last_time = now
            w = BRIGHTNESS_SPRING_DDC if writers else BRIGHTNESS_SPRING_FAST
            broken = False
            for key in list(desired_snapshot):
                if _shutting_down.is_set():
                    break
                target_val = float(desired_snapshot[key])
                p = pos.get(key, float(last.get(key, target_val)))
                v = vel.get(key, 0.0)
                if abs(p - target_val) <= 1.0 and abs(v) <= 3.0:
                    pos[key], vel[key] = target_val, 0.0
                else:
                    x = p - target_val
                    k = v + w * x
                    e = math.exp(-w * dt)
                    p = target_val + (x + k * dt) * e
                    v = (v - k * w * dt) * e
                    if abs(p - target_val) < 1.0 and abs(v) < 3.0:
                        p, v = target_val, 0.0
                    pos[key], vel[key] = p, v
                val = max(0, min(100, int(round(p))))
                if val == last.get(key):
                    continue
                m = monitor_snapshot.get(key)
                if writers and key in writers:
                    writers[key].post(val)
                    last[key] = val
                    _mark_applied(key, val)
                elif m:
                    idx = _sbc_index(m)
                    if idx is None:
                        last[key] = val
                        continue
                    try:
                        with _display_io_lock:
                            sbc.set_brightness(val, display=idx)
                        last[key] = val
                        _mark_applied(key, val)
                        fail_streak = 0
                        schedule_gamma_restore(GAMMA_RESTORE_DELAY)
                    except Exception:
                        schedule_retry()
                        broken = True
                        break
            if broken:
                _brightness_force = True
                _shutting_down.wait(0.3)
                continue

            spent = time.monotonic() - now
            if _shutting_down.wait(max(0.0, BRIGHTNESS_FRAME - spent)):
                break
    finally:
        _close_vcp_writers(writers)

brightness_thread = threading.Thread(target=brightness_worker, daemon=True)
brightness_thread.start()

def enqueue_brightness(value=None, force=False):
    global _brightness_force
    if _shutting_down.is_set():
        return
    if value is None:
        sync_desired_values()
    else:
        val = max(0, min(100, int(round(value))))
        with _monitor_lock:
            for key in desired_values:
                desired_values[key] = val
    if force:
        _brightness_force = True
    brightness_dirty.set()

def restore_original_brightness(timeout=5.0):
    """Restore each monitor's original brightness.

    Returns True when every planned monitor was restored (or there was
    nothing to do). A hung DDC/CI driver can still prevent a write, but
    the budget is per monitor instead of one shared join timeout.
    """
    with _monitor_lock:
        vals = dict(original_brightness)
        monitor_map = dict(MONITOR_BY_KEY)
    if not vals:
        return True
    try:
        live_keys = {m["key"] for m in enumerate_monitors()}
    except Exception:
        live_keys = set()
    if not live_keys:
        _tray_debug("restore: no live monitors; skipping brightness restore")
        return False

    plan = plan_brightness_restore(
        vals, live_keys, lambda key: _sbc_index(monitor_map.get(key)))
    if not plan:
        _tray_debug("restore: nothing restorable (missing/ambiguous monitors)")
        return False

    restored = []
    failed = []
    done = threading.Event()

    def work():
        deadline = time.monotonic() + timeout
        for key, idx, value in plan:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                failed.append(key)
                continue
            if not _display_io_lock.acquire(timeout=min(2.0, remaining)):
                _tray_debug(f"restore: display busy for {key}")
                failed.append(key)
                continue
            try:
                sbc.set_brightness(int(value), display=idx)
                restored.append(key)
            except Exception:
                _tray_debug(f"restore: set_brightness failed for {key} idx={idx}")
                failed.append(key)
            finally:
                try:
                    _display_io_lock.release()
                except Exception:
                    pass
        done.set()

    th = threading.Thread(target=work, daemon=True)
    th.start()
    if not done.wait(timeout + 1.0):
        _tray_debug(
            f"restore: timeout; restored={len(restored)}/{len(plan)}")
        return False
    if failed:
        _tray_debug(
            f"restore: incomplete; restored={len(restored)}/{len(plan)} "
            f"failed={failed}")
        return False
    return True

REAPPLY_DELAYS = (1.5, 5.0)
_monitors_dirty = threading.Event()
_popup_refresh_ref = None
_popup_icons_ref = None

def refresh_monitors():
    global MONITORS, MONITOR_BY_KEY, target, monitor_values, dim_values
    global current_brightness, current_night_light, current_contrast, current_dim
    global _brightness_force
    new = enumerate_monitors()
    if not new:
        return
    _assign_sbc_indices(new)
    with _monitor_lock:
        old = dict(monitor_values)
        old_dims = dict(dim_values)
    fresh = {}
    new_originals = {}
    for m in new:
        fresh[m["key"]] = list(old.get(m["key"], all_values))
        if (m["key"] not in original_brightness
                or original_brightness.get(m["key"]) is None):
            idx = _sbc_index(m)
            if idx is None:
                new_originals[m["key"]] = None
            else:
                try:
                    with _display_io_lock:
                        got = sbc.get_brightness(display=idx)
                    new_originals[m["key"]] = _valid_original_brightness(
                        got[0] if got else None)
                except Exception:
                    new_originals[m["key"]] = None
    with _monitor_lock:
        original_brightness.update(new_originals)
        MONITORS = new
        MONITOR_BY_KEY = {m["key"]: m for m in new}
        monitor_values = fresh
        dim_values = {key: old_dims.get(key, 0) for key in monitor_values}
        target_lost = target != "all" and target not in monitor_values
        if target_lost:
            target = "all"
        current_brightness, current_night_light, current_contrast = target_values()
        current_dim = target_dim()
        for key in list(desired_values):
            if key not in monitor_values:
                desired_values.pop(key, None)
        for key in monitor_values:
            desired_values.setdefault(key, monitor_values[key][0])
    ui_call(_rebuild_dim_overlays)
    if _popup_refresh_ref:
        ui_call(_popup_refresh_ref)
        ui_call(update_popup_labels_and_sliders)
    ui_call(update_tray_icon)
    _brightness_force = True
    brightness_dirty.set()

def reapply_all():
    if _shutting_down.is_set():
        return
    if _monitors_dirty.is_set():
        _monitors_dirty.clear()
        refresh_monitors()
    sync_desired_values()
    enqueue_brightness(None, force=True)
    request_gamma_static()

def schedule_reapply(delays=REAPPLY_DELAYS):
    global _reapply_timer
    if _shutting_down.is_set() or not delays:
        return
    if _reapply_timer:
        _reapply_timer.cancel()

    first, rest = delays[0], delays[1:]

    def fire():
        reapply_all()
        if rest:
            schedule_reapply(tuple(d - first for d in rest))

    _reapply_timer = threading.Timer(first, fire)
    _reapply_timer.daemon = True
    _reapply_timer.start()

WM_DISPLAYCHANGE = 0x007E
WM_POWERBROADCAST = 0x0218
WM_WTSSESSION_CHANGE = 0x02B1
WM_HOTKEY = 0x0312
MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_NOREPEAT = 0x4000
VK_D = 0x44
PBT_APMRESUMESUSPEND = 0x0007
PBT_APMRESUMEAUTOMATIC = 0x0012
PBT_POWERSETTINGCHANGE = 0x8013
WTS_CONSOLE_CONNECT = 0x1
WTS_SESSION_UNLOCK = 0x8
NOTIFY_FOR_THIS_SESSION = 0
DEVICE_NOTIFY_WINDOW_HANDLE = 0
DISPLAY_STATE_ON = 1

class GUID(ctypes.Structure):
    _fields_ = [("Data1", ctypes.c_uint32), ("Data2", ctypes.c_uint16),
                ("Data3", ctypes.c_uint16), ("Data4", ctypes.c_ubyte * 8)]

    def __eq__(self, other):
        return bytes(self) == bytes(other)

GUID_CONSOLE_DISPLAY_STATE = GUID(
    0x6FE69556, 0x704A, 0x47A0,
    (ctypes.c_ubyte * 8)(0x8F, 0x24, 0xC2, 0x8D, 0x93, 0x6F, 0xDA, 0x47))

class POWERBROADCAST_SETTING(ctypes.Structure):
    _fields_ = [("PowerSetting", GUID), ("DataLength", ctypes.c_uint32),
                ("Data", ctypes.c_uint32)]

def start_display_watcher():
    global _watcher_hwnd, _power_notify_handle, _wts_notified, _hotkey_registered

    def run():
        global _watcher_hwnd, _power_notify_handle, _wts_notified
        global _hotkey_registered
        try:
            display_state = {"last": None}

            def on_power_setting(lparam):
                if not lparam:
                    return
                pbs = ctypes.cast(lparam, ctypes.POINTER(POWERBROADCAST_SETTING)).contents
                if pbs.PowerSetting != GUID_CONSOLE_DISPLAY_STATE:
                    return
                state = pbs.Data
                prev = display_state["last"]
                display_state["last"] = state
                if state == DISPLAY_STATE_ON and prev is not None and prev != DISPLAY_STATE_ON:
                    schedule_reapply()

            def wndproc(hwnd, msg, wparam, lparam):
                try:
                    if msg == WM_DISPLAYCHANGE:
                        _monitors_dirty.set()
                        schedule_reapply()
                    elif msg == WM_POWERBROADCAST:
                        if wparam in (PBT_APMRESUMESUSPEND, PBT_APMRESUMEAUTOMATIC):
                            schedule_reapply()
                        elif wparam == PBT_POWERSETTINGCHANGE:
                            on_power_setting(lparam)
                    elif msg == WM_WTSSESSION_CHANGE:
                        if wparam in (WTS_SESSION_UNLOCK, WTS_CONSOLE_CONNECT):
                            schedule_reapply()
                    elif msg == WM_HOTKEY:
                        if wparam == 1:
                            ui_call(_reset_dim)
                            return 0
                except Exception:
                    pass
                return win32gui.DefWindowProc(hwnd, msg, wparam, lparam)

            wc = win32gui.WNDCLASS()
            wc.hInstance = win32api.GetModuleHandle(None)
            wc.lpszClassName = "EyedimWatcher"
            wc.lpfnWndProc = wndproc
            cls = win32gui.RegisterClass(wc)
            hwnd = win32gui.CreateWindow(cls, "EyedimWatcher", 0, 0, 0, 0, 0, 0, 0, wc.hInstance, None)
            _watcher_hwnd = hwnd

            try:
                reg = _user32.RegisterPowerSettingNotification
                reg.restype = ctypes.c_void_p
                reg.argtypes = [wintypes.HANDLE, ctypes.POINTER(GUID), wintypes.DWORD]
                _power_notify_handle = reg(
                    hwnd, ctypes.byref(GUID_CONSOLE_DISPLAY_STATE),
                    DEVICE_NOTIFY_WINDOW_HANDLE)
            except Exception as e:
                print(f"Power setting notification error: {e}")

            try:
                if _wtsapi32 is not None:
                    _wtsapi32.WTSRegisterSessionNotification.argtypes = [
                        wintypes.HWND, wintypes.DWORD]
                    _wtsapi32.WTSRegisterSessionNotification.restype = wintypes.BOOL
                    _wts_notified = bool(
                        _wtsapi32.WTSRegisterSessionNotification(
                            wintypes.HWND(hwnd), NOTIFY_FOR_THIS_SESSION))
            except Exception as e:
                print(f"Session notification error: {e}")

            try:
                user32 = _user32
                user32.RegisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int,
                                                  ctypes.c_uint, ctypes.c_uint]
                _hotkey_registered = bool(user32.RegisterHotKey(
                    hwnd, 1, MOD_CONTROL | MOD_ALT | MOD_NOREPEAT, VK_D))
            except Exception as e:
                print(f"Hotkey registration error: {e}")

            win32gui.PumpMessages()
        except Exception as e:
            print(f"Display watcher error: {e}")

    threading.Thread(target=run, daemon=True).start()

def _stop_display_watcher():
    """Unregister watcher notifications and stop its message pump."""
    global _watcher_hwnd, _power_notify_handle, _wts_notified
    global _hotkey_registered
    hwnd = _watcher_hwnd
    if not hwnd:
        return
    if _hotkey_registered:
        try:
            _user32.UnregisterHotKey(wintypes.HWND(int(hwnd)), 1)
        except Exception:
            pass
        _hotkey_registered = False
    if _power_notify_handle:
        try:
            _user32.UnregisterPowerSettingNotification.argtypes = [ctypes.c_void_p]
            _user32.UnregisterPowerSettingNotification.restype = wintypes.BOOL
            _user32.UnregisterPowerSettingNotification(_power_notify_handle)
        except Exception:
            pass
        _power_notify_handle = None
    if _wts_notified and _wtsapi32 is not None:
        try:
            _wtsapi32.WTSUnRegisterSessionNotification.argtypes = [wintypes.HWND]
            _wtsapi32.WTSUnRegisterSessionNotification.restype = wintypes.BOOL
            _wtsapi32.WTSUnRegisterSessionNotification(wintypes.HWND(int(hwnd)))
        except Exception:
            pass
        _wts_notified = False
    try:
        _user32.PostMessageW(wintypes.HWND(int(hwnd)), 0x0012, 0, 0)
    except Exception:
        pass
    _watcher_hwnd = None

def _commit_user_mode():
    global preset_active, preset_snapshot, dim_all
    with _monitor_lock:
        if preset_snapshot:
            if target != "all":
                for key, vals in preset_snapshot["monitors"].items():
                    if key != target and key in monitor_values:
                        monitor_values[key] = list(vals)
                all_values[:] = preset_snapshot["all"]
                for key, val in preset_snapshot.get("dim_monitors", {}).items():
                    if key != target and key in dim_values:
                        dim_values[key] = val
                dim_all = preset_snapshot.get("dim_all", dim_all)
        preset_active = False
        preset_snapshot = None
    schedule_save()

def _write_target_value(pos, val):
    with _monitor_lock:
        if target == "all":
            all_values[pos] = val
            for vals in monitor_values.values():
                vals[pos] = val
        else:
            monitor_values[target][pos] = val

def set_brightness(val, send_system=True):
    global current_brightness
    current_brightness = max(0, min(100, int(val)))
    _write_target_value(0, current_brightness)
    if send_system:
        enqueue_brightness()
    _commit_user_mode()
    update_tray_icon()
    update_popup_labels_and_sliders()

def set_night_light(val):
    global current_night_light
    current_night_light = max(0, min(100, int(val)))
    _write_target_value(1, current_night_light)
    request_gamma_update(nl=current_night_light)
    _commit_user_mode()
    update_tray_icon()
    update_popup_labels_and_sliders()

def set_contrast(val):
    global current_contrast
    current_contrast = max(0, min(100, int(val)))
    _write_target_value(2, current_contrast)
    request_gamma_update(c=effective_contrast())
    _commit_user_mode()
    update_tray_icon()
    update_popup_labels_and_sliders()

def toggle_preset():
    global preset_active, preset_snapshot, dim_all
    global current_brightness, current_night_light, current_contrast, current_dim

    with _monitor_lock:
        keys = list(monitor_values) if target == "all" else [target]
        if preset_snapshot is not None:
            all_values[:] = preset_snapshot["all"]
            for key, vals in preset_snapshot["monitors"].items():
                if key in monitor_values:
                    monitor_values[key] = list(vals)
            for key, val in preset_snapshot.get("dim_monitors", {}).items():
                if key in dim_values:
                    dim_values[key] = val
            dim_all = preset_snapshot.get("dim_all", dim_all)
            preset_snapshot = None
            preset_active = False
        else:
            preset_snapshot = {
                "all": list(all_values),
                "monitors": {key: list(monitor_values[key]) for key in keys},
                "dim_all": dim_all,
                "dim_monitors": {key: dim_values.get(key, 0) for key in keys},
            }
            for key in keys:
                monitor_values[key] = list(DEFAULT_PRESET)
                dim_values[key] = 0
            if target == "all":
                all_values[:] = list(DEFAULT_PRESET)
                dim_all = 0
            preset_active = True

        current_brightness, current_night_light, current_contrast = target_values()
        current_dim = target_dim()
    update_popup_labels_and_sliders()
    update_tray_icon()
    sync_desired_values()
    enqueue_brightness(None, force=True)
    request_gamma_static()
    _apply_dim_overlays()
    schedule_save()

_font_cache = {}

def _get_font(size):
    if size not in _font_cache:
        for name in ("arialbd.ttf", "segoeuib.ttf", "arial.ttf"):
            try:
                _font_cache[size] = ImageFont.truetype(name, size)
                break
            except Exception:
                continue
        else:
            _font_cache[size] = ImageFont.load_default()
    return _font_cache[size]

def create_app_icon():
    try:
        img = Image.open(_resource_path("icon.ico")).convert("RGBA")
        return img.resize((64, 64), Image.Resampling.LANCZOS)
    except Exception:
        return create_text_icon(current_brightness)

def create_text_icon(brightness_val):
    image = Image.new('RGBA', (64, 64), (0, 0, 0, 0))
    dc = ImageDraw.Draw(image)

    r, g, b = _hex_to_rgb(accent_color)
    line_color = (r, g, b, 255)
    dc.line([(2, 3), (62, 3)], fill=line_color, width=3)
    dc.line([(2, 60), (62, 60)], fill=line_color, width=3)

    text = f"{int(brightness_val)}"
    size = 52 if len(text) == 1 else (46 if len(text) == 2 else 34)
    font = _get_font(size)

    bbox = dc.textbbox((0, 0), text, font=font)
    tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
    dc.text(((64 - tw) // 2 - bbox[0], (64 - th) // 2 - bbox[1]),
            text, fill=(r, g, b), font=font)
    return image

def _sun_photo(size):
    key = ("sun", size)
    def paint(d, k):
        s = size * k
        cx = cy = s / 2.0
        r = s * (5.0 / 22.0)
        d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=SUN_COLOR)
        lw = max(1, int(round(s * (1.8 / 22.0))))
        for i in range(8):
            a = math.radians(i * 45)
            r1 = s * (7.0 / 22.0)
            r2 = s * (10.8 / 22.0)
            d.line([cx + r1 * math.cos(a), cy + r1 * math.sin(a),
                    cx + r2 * math.cos(a), cy + r2 * math.sin(a)],
                   fill=SUN_COLOR, width=lw)
    return _ui_photo(key, size, size, paint)

def draw_vector_sun(canvas, x, y):
    size = int(round(22 * _ui_scale()))
    canvas.create_image(x, y, image=_sun_photo(size), anchor="center")

def _moon_photo(size):
    key = ("moon", size)
    s_ui = _ui_scale()
    k_scale = (size / 24.0) if size else 1.0

    def paint(d, k):
        s = size * k
        cx = cy = s / 2.0
        kk = 0.9 * k_scale
        ox, oy = -0.7 * kk, 0.7 * kk
        pts = [(cx + (px + ox) * k, cy + (py + oy) * k) for px, py in _MOON_PTS]
        d.polygon(pts, fill=MOON_COLOR)
    return _ui_photo(key, size, size, paint)

def draw_vector_moon(canvas, x, y, bg=PANEL_BG):
    size = int(round(26 * _ui_scale()))
    canvas.create_image(x, y, image=_moon_photo(size), anchor="center")

def _moon_points():
    R, rr, ox, oy = 9.0, 9.0, 6.4, -6.4
    d = math.hypot(ox, oy)
    a = (R * R - rr * rr + d * d) / (2 * d)
    h = math.sqrt(max(R * R - a * a, 0))
    th = math.atan2(oy, ox)
    phi = math.atan2(h, a)
    n1, n2 = 48, 32
    outer = [(R * math.cos(t), R * math.sin(t)) for t in
             (th + phi + i * (2 * math.pi - 2 * phi) / n1 for i in range(n1 + 1))]
    psi_c = th + math.pi
    psi = math.atan2(h, d - a)
    inner = [(ox + rr * math.cos(t), oy + rr * math.sin(t)) for t in
             (psi_c - psi + i * 2 * psi / n2 for i in range(n2 + 1))]
    last = outer[-1]
    if math.hypot(inner[0][0] - last[0], inner[0][1] - last[1]) > \
            math.hypot(inner[-1][0] - last[0], inner[-1][1] - last[1]):
        inner.reverse()
    return outer + inner

_MOON_PTS = _moon_points()

_contrast_icon_cache = {}

def _render_contrast_photo(size=18, color="#444444"):
    key = (size, color)
    if key in _contrast_icon_cache:
        return _contrast_icon_cache[key]

    from PIL import ImageFilter, ImageTk
    scale = 4
    s = size * scale
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)

    r, g, b = _hex_to_rgb(color)
    fill_col = (r, g, b, 255)
    pad = 2 * scale
    stroke_w = 2 * scale

    d.pieslice([pad, pad, s - 1 - pad, s - 1 - pad], start=-90, end=90, fill=fill_col)
    d.ellipse([pad, pad, s - 1 - pad, s - 1 - pad], outline=fill_col, width=stroke_w)

    final_img = img.resize((size, size), Image.Resampling.LANCZOS).filter(
        ImageFilter.UnsharpMask(radius=0.6, percent=90, threshold=2)
    )
    photo = ImageTk.PhotoImage(final_img)
    _contrast_icon_cache[key] = photo
    return photo

def draw_vector_contrast(canvas, x, y, color=None):
    size = int(round(18 * _ui_scale()))
    photo = _render_contrast_photo(size, color=color or ICON_COLOR)
    canvas.create_image(x, y, image=photo, anchor="center")

_dim_icon_cache = {}

def _render_dim_photo(size=18, color="#444444"):
    key = (size, color)
    if key in _dim_icon_cache:
        return _dim_icon_cache[key]

    from PIL import ImageFilter, ImageTk
    scale = 4
    s = size * scale
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    r, g, b = _hex_to_rgb(color)
    stroke = 2 * scale
    x0, y0 = 2 * scale, 3 * scale
    x1, y1 = s - 2 * scale, s - 7 * scale
    radius = 2 * scale
    d.rounded_rectangle([x0, y0, x1, y1], radius=radius, outline=(r, g, b, 255),
                        width=stroke)
    inset = 2.4 * scale
    d.rounded_rectangle([x0 + inset, y0 + inset, x1 - inset, y1 - inset],
                        radius=max(1, int(radius * 0.7)),
                        fill=(70, 70, 74, 235))
    cx = s // 2
    d.line([cx, y1, cx, y1 + 2 * scale], fill=(r, g, b, 255), width=stroke)
    d.line([cx - 4 * scale, y1 + 2 * scale, cx + 4 * scale, y1 + 2 * scale],
           fill=(r, g, b, 255), width=stroke)

    final_img = img.resize((size, size), Image.Resampling.LANCZOS).filter(
        ImageFilter.UnsharpMask(radius=0.6, percent=90, threshold=2))
    photo = ImageTk.PhotoImage(final_img)
    _dim_icon_cache[key] = photo
    return photo

def draw_vector_dim(canvas, x, y):
    size = int(round(18 * _ui_scale()))
    canvas.create_image(x, y, image=_render_dim_photo(size, color=ICON_COLOR), anchor="center")

def _gear_photo(size, color):
    key = ("gear", size, color)
    def paint(d, k):
        s = size * k
        cx = cy = s / 2.0
        f = s / 24.0
        r_in = 3 * f
        r_teeth = 7 * f
        r_out = 10 * f
        lw = max(1, int(round(1.4 * f)))
        d.ellipse([cx - r_in, cy - r_in, cx + r_in, cy + r_in],
                  outline=color, width=lw)
        for i in range(8):
            a = math.radians(i * 45)
            d.line([cx + r_teeth * math.cos(a), cy + r_teeth * math.sin(a),
                    cx + r_out * math.cos(a), cy + r_out * math.sin(a)],
                   fill=color, width=max(1, lw + 1))
        d.ellipse([cx - 1.6 * f, cy - 1.6 * f, cx + 1.6 * f, cy + 1.6 * f],
                  fill=color)
    return _ui_photo(key, size, size, paint)

def draw_vector_gear(canvas, x, y, color=MOON_COLOR):
    size = int(round(24 * _ui_scale()))
    canvas.create_image(x, y, image=_gear_photo(size, color), anchor="center")

_palette_icon_cache = {}

def _render_hsv_wheel_photo(size=18, ring=False):
    key = ("ring" if ring else "wheel", size)
    if key in _palette_icon_cache:
        return _palette_icon_cache[key]

    from PIL import ImageTk
    scale = 4
    s = size * scale
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    px = img.load()

    cx = (s - 1) / 2.0
    cy = (s - 1) / 2.0
    r_max = s * 0.46
    r_min = r_max * 0.52 if ring else 0.0

    for y in range(s):
        for x in range(s):
            dx = x - cx
            dy = y - cy
            dist = math.hypot(dx, dy)
            if dist <= r_max and (not ring or dist >= r_min):
                ang = (math.degrees(math.atan2(dy, dx)) + 360.0) % 360.0
                sat = 1.0 if ring else min(1.0, dist / r_max)
                r, g, b = _hsv_to_rgb(ang, sat, 1.0)
                alpha = 255
                if r_max - dist < 1.5:
                    alpha = int(255 * max(0.0, (r_max - dist) / 1.5))
                elif ring and dist - r_min < 1.5:
                    alpha = int(255 * max(0.0, (dist - r_min) / 1.5))
                px[x, y] = (int(r), int(g), int(b), alpha)

    final_img = img.resize((size, size), Image.Resampling.LANCZOS)
    photo = ImageTk.PhotoImage(final_img)
    _palette_icon_cache[key] = photo
    return photo

def draw_vector_palette(canvas, x, y, dot_color=DEFAULT_ACCENT):
    size = int(round(18 * _ui_scale()))
    photo = _render_hsv_wheel_photo(size, ring=False)
    canvas.create_image(x, y, image=photo, anchor="center")

def _round_rect_photo(w, h, color, radius):
    key = ("round", w, h, color, radius)

    def paint(d, k):
        sw, sh = w * k, h * k
        r = max(1, radius * k)
        d.rounded_rectangle([0, 0, sw - 1, sh - 1], radius=r, fill=color)
        if sw > 4 * r:
            inset = max(1, int(round(k)))
            d.line([(r, inset), (sw - r, inset)],
                   fill=(255, 255, 255, 55), width=max(1, inset))
    return _ui_photo(key, w, h, paint)

def draw_round_rect(canvas, w, h, color, radius=6):
    if w < 2 or h < 2:
        return
    radius = int(round(radius * _ui_scale()))
    photo = _round_rect_photo(int(w), int(h), color, radius)
    canvas.create_image(0, 0, image=photo, anchor="nw")

_eyedropper_icon_cache = {}

def _render_eyedropper_photo(size=24, color="#444444"):
    key = (size, color)
    if key in _eyedropper_icon_cache:
        return _eyedropper_icon_cache[key]

    from PIL import ImageTk, ImageFilter
    s = size * 6
    layer = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    ar, ag, ab = _hex_to_rgb(color)
    if 0.299 * ar + 0.587 * ag + 0.114 * ab < 60:
        ar = int(ar + (255 - ar) * 0.45)
        ag = int(ag + (255 - ag) * 0.45)
        ab = int(ab + (255 - ab) * 0.45)
    acc = (ar, ag, ab, 255)
    outline = (54, 55, 62, 255)
    body = (247, 248, 251, 255)
    metal = (140, 141, 151, 255)
    ow = max(2, int(round(s * 0.030)))
    cx = s / 2.0

    bw = int(s * 0.22)
    bh = int(s * 0.21)
    bx = cx - bw / 2.0
    by = s * 0.055
    d.ellipse([bx, by, bx + bw, by + bh], fill=acc, outline=outline, width=ow)
    d.arc([bx + s * 0.035, by + s * 0.03, bx + bw - s * 0.05, by + bh - s * 0.055],
          start=110, end=230, fill=(255, 255, 255, 110), width=max(2, ow // 2))

    collar_y = by + bh
    collar_h = s * 0.032
    collar_w = s * 0.10
    d.rectangle([cx - collar_w / 2, collar_y, cx + collar_w / 2, collar_y + collar_h],
                fill=metal, outline=outline, width=ow)

    barrel_top = collar_y + collar_h
    barrel_bottom = s * 0.64
    barrel_w = s * 0.082
    d.rounded_rectangle([cx - barrel_w / 2, barrel_top, cx + barrel_w / 2, barrel_bottom],
                        radius=int(s * 0.012), fill=body, outline=outline, width=ow)
    liquid_top = barrel_bottom - s * 0.14
    d.rectangle([cx - barrel_w / 2 + ow, liquid_top,
                 cx + barrel_w / 2 - ow, barrel_bottom - ow], fill=acc)
    d.line([cx - barrel_w * 0.18, barrel_top + s * 0.02,
            cx - barrel_w * 0.18, liquid_top - s * 0.01],
           fill=(255, 255, 255, 110), width=max(2, ow // 2))

    tip_end = s * 0.875
    tip_half = s * 0.013
    tip_wide = barrel_w / 2.0
    cone = [(cx - tip_wide, barrel_bottom), (cx + tip_wide, barrel_bottom),
            (cx + tip_half, tip_end), (cx - tip_half, tip_end)]
    d.polygon(cone, fill=metal, outline=outline)
    d.line(cone + [cone[0]], fill=outline, width=ow, joint="curve")

    drop_y = s * 0.955
    drop_r = s * 0.024
    d.ellipse([cx - drop_r, drop_y - drop_r, cx + drop_r, drop_y + drop_r],
              fill=acc, outline=outline, width=max(2, ow // 2))
    d.polygon([(cx - drop_r * 0.8, drop_y - drop_r * 0.5),
               (cx + drop_r * 0.8, drop_y - drop_r * 0.5),
               (cx, drop_y - drop_r * 2.0)], fill=acc, outline=outline)

    rot = layer.rotate(-45, resample=Image.Resampling.BICUBIC, expand=True)
    bbox = rot.getbbox()
    if bbox:
        rot = rot.crop(bbox)
    side = max(rot.size)
    square = Image.new("RGBA", (side, side), (0, 0, 0, 0))
    square.alpha_composite(rot, ((side - rot.width) // 2, (side - rot.height) // 2))
    pad = int(side * 0.04)
    padded = Image.new("RGBA", (side + 2 * pad, side + 2 * pad), (0, 0, 0, 0))
    padded.alpha_composite(square, (pad, pad))

    final_img = padded.resize((size, size), Image.Resampling.LANCZOS).filter(
        ImageFilter.UnsharpMask(radius=0.5, percent=80, threshold=2))
    photo = ImageTk.PhotoImage(final_img)
    _eyedropper_icon_cache[key] = photo
    return photo

def draw_vector_eyedropper(canvas, x, y, color=DEFAULT_ACCENT):
    size = int(round(26 * _ui_scale()))
    photo = _feather_photo(size, color=color)
    if photo is None:
        photo = _render_eyedropper_photo(size, color=color)
    canvas.create_image(x, y, image=photo, anchor="center")

def _sample_cursor_rgb():
    user32 = _user32
    gdi32 = _gdi32
    if user32 is None or gdi32 is None:
        return None
    pt = wintypes.POINT()
    if not user32.GetCursorPos(ctypes.byref(pt)):
        return None
    hdc = user32.GetDC(None)
    if not hdc:
        return None
    try:
        colorref = gdi32.GetPixel(hdc, pt.x, pt.y)
        if colorref == 0xFFFFFFFF:
            return None
        return (colorref & 0xFF, (colorref >> 8) & 0xFF, (colorref >> 16) & 0xFF)
    finally:
        user32.ReleaseDC(None, hdc)

def _extract_hex_code(raw_text):
    if not raw_text:
        return ""
    m = re.search(r"#?([0-9a-fA-F]{6})", str(raw_text).strip())
    if not m:
        return ""
    return ("#" + m.group(1)).lower()

def close_color_picker():
    global color_picker_window, _picking_color, _color_focus_job
    if _color_focus_job is not None:
        try:
            root_window.after_cancel(_color_focus_job)
        except Exception:
            pass
        _color_focus_job = None
    _picking_color = False
    _set_dim_suppressed(False)
    win = color_picker_window
    color_picker_window = None
    if win:
        try:
            win.attributes("-alpha", 1.0)
        except Exception:
            pass
        try:
            win.destroy()
        except Exception:
            pass

def _cancel_popup_autoclose():
    global _popup_close_job
    if _popup_close_job is not None:
        try:
            root_window.after_cancel(_popup_close_job)
        except Exception:
            pass
        _popup_close_job = None

def _popup_autoclose_check():
    global _popup_close_job
    _popup_close_job = None
    if popup_window is None:
        return
    if _picking_color or color_picker_window is not None:
        return
    if time.monotonic() - _popup_opened_at < 0.5:
        _popup_close_job = root_window.after(120, _popup_autoclose_check)
        return
    close_popup()

def _schedule_popup_autoclose():
    global _popup_close_job
    _cancel_popup_autoclose()
    _popup_close_job = root_window.after(160, _popup_autoclose_check)

def _cancel_popup_watch():
    global _popup_watch_job
    if _popup_watch_job is not None:
        try:
            root_window.after_cancel(_popup_watch_job)
        except Exception:
            pass
        _popup_watch_job = None

def _popup_watch_check():
    global _popup_watch_job
    _popup_watch_job = None
    if popup_window is None:
        return
    if color_picker_window is not None:
        _popup_watch_job = root_window.after(180, _popup_watch_check)
        return
    if time.monotonic() - _popup_opened_at < 0.5:
        _popup_watch_job = root_window.after(180, _popup_watch_check)
        return
    try:
        hwnd = _dim_root_hwnd(popup_window) or popup_window.winfo_id()
        fg = _user32.GetForegroundWindow()
        if fg and (fg == hwnd or _user32.GetAncestor(fg, 2) == hwnd):
            _popup_watch_job = root_window.after(180, _popup_watch_check)
            return
    except Exception:
        pass
    close_popup()

def _start_popup_watch():
    global _popup_watch_job
    _cancel_popup_watch()
    _popup_watch_job = root_window.after(200, _popup_watch_check)

def _cancel_mouse_watch():
    global _mouse_watch_job
    if _mouse_watch_job is not None:
        try:
            root_window.after_cancel(_mouse_watch_job)
        except Exception:
            pass
        _mouse_watch_job = None

def _hwnd_inside(hwnd, top):
    if not hwnd or not top:
        return False
    try:
        user32 = _user32
        rh = user32.GetAncestor(hwnd, 2) or hwnd
        rt = user32.GetAncestor(top, 2) or top
        return rh == rt
    except Exception:
        return False

def _mouse_watch_check():
    global _mouse_watch_job, _mouse_watch_armed, _mouse_was_down
    _mouse_watch_job = None
    if popup_window is None:
        _destroy_orphan_popups()
        return
    try:
        import ctypes.wintypes as wt
        down = bool(_user32.GetAsyncKeyState(0x01) & 0x8000)
        if not _mouse_watch_armed:
            if not down:
                _mouse_watch_armed = True
            _mouse_watch_job = root_window.after(70, _mouse_watch_check)
            return
        if down and not _mouse_was_down:
            pt = wt.POINT()
            _user32.GetCursorPos(ctypes.byref(pt))
            hwnd = _user32.WindowFromPoint(pt)
            popup_hwnd = _dim_root_hwnd(popup_window) or popup_window.winfo_id()
            if color_picker_window is not None:
                # The click that opened the Color window is still inside the
                # popup; ignore that initiating click (and short follow-ups).
                if time.monotonic() - _color_opened_at < 0.35:
                    _mouse_was_down = down
                    _mouse_watch_job = root_window.after(70, _mouse_watch_check)
                    return
                color_hwnd = _dim_root_hwnd(color_picker_window) or color_picker_window.winfo_id()
                if _hwnd_inside(hwnd, color_hwnd):
                    _mouse_was_down = down
                    _mouse_watch_job = root_window.after(70, _mouse_watch_check)
                    return
                close_color_picker()
                if _hwnd_inside(hwnd, popup_hwnd):
                    try:
                        popup_window.focus_force()
                    except Exception:
                        pass
                    _mouse_was_down = down
                    _mouse_watch_job = root_window.after(70, _mouse_watch_check)
                    return
            if not _hwnd_inside(hwnd, popup_hwnd):
                close_popup()
                return
        _mouse_was_down = down
    except Exception:
        pass
    if popup_window is not None:
        _mouse_watch_job = root_window.after(70, _mouse_watch_check)

def _start_mouse_watch():
    global _mouse_watch_job, _mouse_watch_armed, _mouse_was_down
    _cancel_mouse_watch()
    _mouse_watch_armed = bool(_user32.GetAsyncKeyState(0x01) & 0x8000)
    _mouse_was_down = _mouse_watch_armed
    _mouse_watch_job = root_window.after(80, _mouse_watch_check)

def _popup_orphans():
    try:
        return [w for w in root_window.winfo_children()
                if getattr(w, "_is_eyedim_popup", False) and w is not popup_window]
    except Exception:
        return []

def _has_orphan_popup():
    return bool(_popup_orphans())

def _destroy_orphan_popups():
    for w in _popup_orphans():
        try:
            w.destroy()
        except Exception:
            pass

def close_popup():
    global popup_window, brightness_slider_ref, night_slider_ref, contrast_slider_ref
    global _last_popup_close_at
    _cancel_popup_autoclose()
    _cancel_popup_watch()
    _cancel_mouse_watch()
    _last_popup_close_at = time.monotonic()
    _hide_tooltip()
    global brightness_label_ref, night_label_ref, contrast_label_ref
    global mode_btn_redraw_ref, palette_btn_redraw_ref
    global mini_map_canvas_ref, target_name_ref, target_sub_ref, all_link_ref
    global _popup_refresh_ref, _popup_icons_ref, _mini_hover_key
    global dim_slider_ref, dim_label_ref
    close_color_picker()
    _hide_monitor_outline()
    _mini_hover_key = None
    _popup_refresh_ref = None
    _popup_icons_ref = None
    mini_map_canvas_ref = None
    target_name_ref = None
    target_sub_ref = None
    all_link_ref = None
    dim_slider_ref = None
    dim_label_ref = None
    mode_btn_redraw_ref = None
    palette_btn_redraw_ref = None
    brightness_slider_ref = None
    night_slider_ref = None
    contrast_slider_ref = None
    brightness_label_ref = None
    night_label_ref = None
    contrast_label_ref = None
    if popup_window:
        win = popup_window
        # Hide before destroying: destroying a visible topmost window while
        # another app is being activated can leave a stale/partial window.
        try:
            win.withdraw()
            win.update_idletasks()
        except Exception:
            pass
        destroyed = False
        for _attempt in range(2):
            try:
                win.destroy()
                destroyed = True
                break
            except Exception as exc:
                _tray_debug(f"close_popup destroy failed: {exc!r}")
                try:
                    win.withdraw()
                except Exception:
                    pass
        if not destroyed:
            try:
                win.tk.call("destroy", win._w)
            except Exception:
                pass
        popup_window = None
    _destroy_orphan_popups()

def close_about():
    global about_window
    if about_window:
        try:
            about_window.destroy()
        except Exception:
            pass
        about_window = None

_spectrum_photo_cache = OrderedDict()
_SPECTRUM_CACHE_MAX = 16

def _build_excel_spectrum_image(w, h, lum=1.0):
    lum_q = int(round(max(0.1, min(1.0, lum)) * 100))
    key = ("excel_sv", w, h, lum_q)
    if key in _spectrum_photo_cache:
        return _spectrum_photo_cache[key]
    img = Image.new("RGB", (w, h))
    px = img.load()
    lum_f = lum_q / 100.0
    for y in range(h):
        t_y = y / max(1, h - 1)
        sat = max(0.08, 1.0 - 0.92 * (t_y ** 1.25))
        val = max(0.22, (1.0 - 0.55 * (t_y ** 1.15)) * lum_f)
        for x in range(w):
            hue = (x / max(1, w - 1)) * 359.0
            r, g, b = _hsv_to_rgb(hue, sat, val)
            px[x, y] = (int(round(r)), int(round(g)), int(round(b)))
    _spectrum_photo_cache[key] = img
    if len(_spectrum_photo_cache) > _SPECTRUM_CACHE_MAX:
        _spectrum_photo_cache.popitem(last=False)
    return img

def _build_lum_bar_image(w, h, hue_deg, sat):
    key = ("excel_lum", w, h, int(round(hue_deg)) % 360, int(round(sat * 100)))
    if key in _spectrum_photo_cache:
        return _spectrum_photo_cache[key]
    img = Image.new("RGB", (w, h))
    px = img.load()
    h_deg = key[3]
    s_f = key[4] / 100.0
    for y in range(h):
        v = 1.0 - 0.88 * (y / max(1, h - 1))
        r, g, b = _hsv_to_rgb(h_deg, s_f, v)
        row_col = (int(round(r)), int(round(g)), int(round(b)))
        for x in range(w):
            px[x, y] = row_col
    _spectrum_photo_cache[key] = img
    if len(_spectrum_photo_cache) > _SPECTRUM_CACHE_MAX:
        _spectrum_photo_cache.popitem(last=False)
    return img

def open_color_picker():
    ui_call(_show_color_picker_ui)

def _show_color_picker_ui():
    global color_picker_window, _picking_color, _color_opened_at
    if color_picker_window is not None:
        try:
            color_picker_window.focus_force()
            return
        except Exception:
            color_picker_window = None

    _picking_color = True
    prev_accent = accent_color
    init_r, init_g, init_b = _hex_to_rgb(accent_color)
    h0, s0, v0 = _rgb_to_hsv(init_r, init_g, init_b)
    state = {
        "hue": h0 if (s0 > 0.02 and v0 > 0.02) else 32.0,
        "sat": max(0.08, min(1.0, s0 if s0 > 0.02 else 0.9)),
        "val": max(0.22, min(1.0, v0 if v0 > 0.02 else 0.85)),
        "lum": 1.0,
        "hex": accent_color,
        "sampling": False,
        "wait_release": False,
        "sample_job": None,
        "sample_prev_hex": accent_color,
    }

    scale = _ui_scale()
    spec_w = int(264 * scale)
    spec_h = int(136 * scale)
    lum_w = int(18 * scale)
    swatch_sz = int(76 * scale)
    ctrl_h = int(30 * scale)

    root_window.update_idletasks()
    win = tk.Toplevel(root_window)
    color_picker_window = win
    win.withdraw()
    win.title(t("color_dialog_title"))
    try:
        win.iconbitmap(_resource_path("icon.ico"))
    except Exception:
        pass
    win.minsize(int(310 * scale), 1)
    win.attributes("-topmost", True)
    win.resizable(False, False)
    win.configure(bg=PANEL_BG)

    win.update_idletasks()
    try:
        hwnd = _user32.GetParent(win.winfo_id())
        if not hwnd:
            hwnd = win.winfo_id()
        _dwmapi.DwmSetWindowAttribute(
            hwnd, DWMWA_WINDOW_CORNER_PREFERENCE,
            ctypes.byref(ctypes.c_int(2)), ctypes.sizeof(ctypes.c_int))
        _apply_dark_titlebar(hwnd)
    except Exception:
        pass

    outer = tk.Frame(win, padx=int(12 * scale), pady=int(12 * scale), bg=PANEL_BG)
    outer.pack(fill=tk.BOTH, expand=True)

    top_row = tk.Frame(outer, bg=PANEL_BG)
    top_row.pack(anchor="w")

    spec_canvas = tk.Canvas(top_row, width=spec_w, height=spec_h,
                           highlightthickness=1, highlightbackground=BORDER_COLOR,
                           bg=PANEL_BG, cursor="crosshair")
    spec_canvas.pack(side=tk.LEFT)

    lum_canvas = tk.Canvas(top_row, width=lum_w, height=spec_h,
                          highlightthickness=1, highlightbackground=BORDER_COLOR,
                          bg=PANEL_BG, cursor="hand2")
    lum_canvas.pack(side=tk.LEFT, padx=(int(8 * scale), 0))

    from PIL import ImageTk
    imgs = {"spec": None, "spec_key": None, "lum": None, "lum_key": None}

    def current_hex():
        r, g, b = _hsv_to_rgb(state["hue"], state["sat"], state["val"] * state["lum"])
        return _rgb_to_hex(r, g, b)

    def render_spectrum():
        lum_q = int(round(state["lum"] * 100))
        k = (spec_w, spec_h, lum_q)
        if imgs["spec_key"] != k or imgs["spec"] is None:
            pil_s = _build_excel_spectrum_image(spec_w, spec_h, state["lum"])
            imgs["spec"] = ImageTk.PhotoImage(pil_s, master=spec_canvas)
            imgs["spec_key"] = k
        spec_canvas.delete("all")
        spec_canvas.create_image(0, 0, image=imgs["spec"], anchor="nw")

        cx = (state["hue"] % 360.0) / 359.0 * (spec_w - 1)
        t_y = ((1.0 - state["sat"]) / 0.92) ** (1.0 / 1.25)
        cy = max(0.0, min(float(spec_h - 1), t_y * (spec_h - 1)))
        spec_canvas.create_line(cx - 7, cy, cx - 2, cy, fill="#ffffff", width=2)
        spec_canvas.create_line(cx + 2, cy, cx + 7, cy, fill="#ffffff", width=2)
        spec_canvas.create_line(cx, cy - 7, cx, cy - 2, fill="#ffffff", width=2)
        spec_canvas.create_line(cx, cy + 2, cx, cy + 7, fill="#ffffff", width=2)
        spec_canvas.create_line(cx - 6, cy, cx - 2, cy, fill="#111111", width=1)
        spec_canvas.create_line(cx + 2, cy, cx + 6, cy, fill="#111111", width=1)
        spec_canvas.create_line(cx, cy - 6, cx, cy - 2, fill="#111111", width=1)
        spec_canvas.create_line(cx, cy + 2, cx, cy + 6, fill="#111111", width=1)

    def render_lum():
        lk = (lum_w, spec_h, int(round(state["hue"])) % 360, int(round(state["sat"] * 100)))
        if imgs["lum_key"] != lk or imgs["lum"] is None:
            pil_l = _build_lum_bar_image(lum_w, spec_h, state["hue"], state["sat"])
            imgs["lum"] = ImageTk.PhotoImage(pil_l, master=lum_canvas)
            imgs["lum_key"] = lk
        lum_canvas.delete("all")
        lum_canvas.create_image(0, 0, image=imgs["lum"], anchor="nw")
        ly = (1.0 - state["lum"]) / 0.88 * (spec_h - 1)
        ly = max(1.0, min(float(spec_h - 2), ly))
        lum_canvas.create_rectangle(0, ly - 2, lum_w - 1, ly + 2,
                                    outline="#18181b", fill="#ffffff", width=1)

    def apply_hsv_from_hex(norm_hex):
        r, g, b = _hex_to_rgb(norm_hex)
        h, sat_v, v_v = _rgb_to_hsv(r, g, b)
        if sat_v > 0.02 and v_v > 0.02:
            state["hue"] = h
        state["sat"] = max(0.08, min(1.0, sat_v))
        if v_v >= 0.22:
            state["val"] = min(1.0, v_v)
            state["lum"] = 1.0
        else:
            state["val"] = 0.22
            state["lum"] = max(0.12, v_v / 0.22)
        render_lum()
        render_spectrum()

    def on_spec_event(event):
        x = max(0.0, min(float(spec_w - 1), float(event.x)))
        y = max(0.0, min(float(spec_h - 1), float(event.y)))
        state["hue"] = (x / max(1, spec_w - 1)) * 359.0
        ty = y / max(1, spec_h - 1)
        state["sat"] = max(0.08, min(1.0, 1.0 - 0.92 * (ty ** 1.25)))
        state["val"] = max(0.22, min(1.0, 1.0 - 0.55 * (ty ** 1.15)))
        render_spectrum()
        render_lum()
        update_live_preview(current_hex())

    def on_lum_event(event):
        y = max(0.0, min(float(spec_h - 1), float(event.y)))
        state["lum"] = max(0.12, min(1.0, 1.0 - 0.88 * (y / max(1, spec_h - 1))))
        render_lum()
        render_spectrum()
        update_live_preview(current_hex())

    def on_lum_wheel(event):
        raw_delta = getattr(event, "delta", 0)
        if raw_delta:
            notches = raw_delta / 120.0
        else:
            notches = 1.0 if getattr(event, "num", 0) == 4 else -1.0
        state["lum"] = max(0.12, min(1.0, state["lum"] + notches * 0.015))
        render_lum()
        render_spectrum()
        update_live_preview(current_hex())

    spec_canvas.bind("<Button-1>", on_spec_event)
    spec_canvas.bind("<B1-Motion>", on_spec_event)
    lum_canvas.bind("<Button-1>", on_lum_event)
    lum_canvas.bind("<B1-Motion>", on_lum_event)
    lum_canvas.bind("<MouseWheel>", on_lum_wheel)
    lum_canvas.bind("<Button-4>", on_lum_wheel)
    lum_canvas.bind("<Button-5>", on_lum_wheel)

    bottom_section = tk.Frame(outer, bg=PANEL_BG)
    bottom_section.pack(fill=tk.X, pady=(int(10 * scale), 0))

    swatch_canvas = tk.Canvas(bottom_section, width=swatch_sz, height=swatch_sz,
                              bg=PANEL_BG, highlightthickness=0)
    swatch_canvas.pack(side=tk.LEFT, anchor="s")

    right_col = tk.Frame(bottom_section, bg=PANEL_BG)
    right_col.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(int(10 * scale), 0))

    tk.Label(right_col, text=t("color_recent"), font=("Segoe UI", 8),
             fg=MUTED_COLOR, bg=PANEL_BG).pack(anchor="w", pady=(0, int(4 * scale)))

    history_frame = tk.Frame(right_col, bg=PANEL_BG)
    history_frame.pack(anchor="w")

    def select_history_color(col):
        norm = _normalize_hex_color(col, DEFAULT_ACCENT)
        apply_hsv_from_hex(norm)
        update_live_preview(norm)

    for col in color_history[:COLOR_HISTORY_MAX]:
        sw = tk.Canvas(history_frame, width=int(21 * scale), height=int(21 * scale),
                       bg=PANEL_BG, highlightthickness=0, cursor="hand2")
        sw.pack(side=tk.LEFT, padx=(0, int(4 * scale)))
        sw.create_rectangle(0, 0, int(20 * scale), int(20 * scale), fill=col,
                            outline=TEXT_COLOR if col == state["hex"] else BORDER_COLOR, width=1)
        sw.bind("<Button-1>", lambda e, c=col: select_history_color(c))

    controls_row = tk.Frame(right_col, bg=PANEL_BG)
    controls_row.pack(fill=tk.X, pady=(int(8 * scale), 0))

    hex_var = tk.StringVar(value=state["hex"].upper())
    _updating_hex_entry = False

    def _set_entry_text(txt):
        nonlocal _updating_hex_entry
        _updating_hex_entry = True
        try:
            hex_var.set(txt)
        finally:
            _updating_hex_entry = False

    def _paint_swatch(hex_col):
        swatch_canvas.delete("all")
        swatch_canvas.create_rectangle(0, 0, swatch_sz - 1, swatch_sz - 1,
                                       fill=hex_col, outline=BORDER_COLOR, width=1)

    def sync_from_hex_string(raw_text, apply_preview=True):
        extracted = _extract_hex_code(raw_text)
        if not extracted:
            return False
        apply_hsv_from_hex(extracted)
        if apply_preview:
            update_live_preview(extracted, sync_entry=False)
        else:
            state["hex"] = extracted
            _paint_swatch(extracted)
        return True

    def on_hex_var_change(*args):
        if _updating_hex_entry:
            return
        extracted = _extract_hex_code(hex_var.get())
        if extracted:
            sync_from_hex_string(extracted, apply_preview=True)

    hex_var.trace_add("write", on_hex_var_change)

    hex_border = tk.Frame(controls_row, bg=BORDER_COLOR, padx=1, pady=1,
                          width=int(78 * scale), height=ctrl_h)
    hex_border.pack(side=tk.LEFT)
    hex_border.pack_propagate(False)

    hex_entry = tk.Entry(
        hex_border,
        textvariable=hex_var,
        font=("Segoe UI", 8),
        fg=FIELD_FG,
        bg=FIELD_BG,
        readonlybackground=FIELD_BG,
        relief="flat",
        bd=0,
        justify="center",
        insertbackground=TEXT_COLOR,
        highlightthickness=0,
        exportselection=True,
    )
    hex_entry.pack(fill=tk.BOTH, expand=True)

    def do_hex_copy(event=None):
        try:
            if hex_entry.selection_present():
                txt = hex_entry.selection_get()
            else:
                txt = hex_var.get().strip() or state["hex"].upper()
            win.clipboard_clear()
            win.clipboard_append(txt)
            win.update()
        except Exception:
            pass
        return "break"

    def do_hex_cut(event=None):
        do_hex_copy()
        try:
            if hex_entry.selection_present():
                hex_entry.delete(tk.SEL_FIRST, tk.SEL_LAST)
            else:
                _set_entry_text("")
        except Exception:
            pass
        return "break"

    def do_hex_paste(event=None):
        hex_entry.focus_set()
        try:
            clip = win.clipboard_get()
        except Exception:
            return "break"
        extracted = _extract_hex_code(clip)
        if extracted:
            _set_entry_text(extracted.upper())
            hex_entry.icursor(tk.END)
            sync_from_hex_string(extracted, apply_preview=True)
        return "break"

    def do_hex_select_all(event=None):
        hex_entry.focus_set()
        hex_entry.select_range(0, tk.END)
        hex_entry.icursor(tk.END)
        return "break"

    def on_hex_ctrl_key(event):
        kc = getattr(event, "keycode", 0)
        if kc == 67:
            return do_hex_copy(event)
        elif kc == 86:
            return do_hex_paste(event)
        elif kc == 88:
            return do_hex_cut(event)
        elif kc == 65:
            return do_hex_select_all(event)
        return None

    def on_hex_click(event=None):
        hex_entry.focus_set()

    def on_hex_enter(event=None):
        extracted = _extract_hex_code(hex_var.get())
        if extracted:
            _set_entry_text(extracted.upper())
            if sync_from_hex_string(extracted, apply_preview=True):
                apply_and_close()
        return "break"

    def on_hex_focus_out(event=None):
        extracted = _extract_hex_code(hex_var.get())
        if extracted:
            _set_entry_text(extracted.upper())
            sync_from_hex_string(extracted, apply_preview=True)
        else:
            _set_entry_text(state["hex"].upper())

    hex_menu = tk.Menu(hex_entry, tearoff=0)
    hex_menu.add_command(label="Копировать" if LANG == "ru" else "Copy", command=do_hex_copy)
    hex_menu.add_command(label="Вставить" if LANG == "ru" else "Paste", command=do_hex_paste)
    hex_menu.add_command(label="Выделить всё" if LANG == "ru" else "Select All", command=do_hex_select_all)

    def show_hex_menu(event):
        hex_entry.focus_set()
        try:
            hex_menu.tk_popup(event.x_root, event.y_root)
        finally:
            hex_menu.grab_release()

    hex_entry.bind("<Button-1>", on_hex_click)
    hex_entry.bind("<Button-3>", show_hex_menu)
    hex_entry.bind("<Control-KeyPress>", on_hex_ctrl_key)
    hex_entry.bind("<Shift-Insert>", do_hex_paste)
    hex_entry.bind("<Control-Insert>", do_hex_copy)
    hex_entry.bind("<Return>", on_hex_enter)
    hex_entry.bind("<FocusOut>", on_hex_focus_out)

    eye_canvas = tk.Canvas(controls_row, width=ctrl_h, height=ctrl_h, bg=PANEL_BG,
                           highlightthickness=0, cursor="hand2")
    eye_canvas.pack(side=tk.LEFT, padx=(int(6 * scale), 0))

    def draw_eye_btn(hover=False):
        eye_canvas.delete("all")
        if state["sampling"]:
            col = ACCENT_SOFT_HOVER if hover else ACCENT_SOFT
        else:
            col = BTN_BG_HOVER if hover else BTN_BG
        draw_round_rect(eye_canvas, ctrl_h, ctrl_h, col, radius=6)
        photo = _feather_photo(int(round(ctrl_h * 0.52)), TEXT_COLOR)
        if photo is not None:
            eye_canvas.create_image(ctrl_h // 2, ctrl_h // 2,
                                    image=photo, anchor="center")
        else:
            draw_vector_eyedropper(eye_canvas, ctrl_h // 2, ctrl_h // 2,
                                   color=TEXT_COLOR)

    def update_live_preview(hex_col, sync_entry=True):
        state["hex"] = hex_col
        set_accent_color(hex_col, record_history=False, persist=False)
        _paint_swatch(hex_col)
        if sync_entry:
            _set_entry_text(hex_col.upper())
        draw_eye_btn()

    def stop_eyedropper(restore_on_cancel=False):
        if state["sample_job"] is not None:
            try:
                root_window.after_cancel(state["sample_job"])
            except Exception:
                pass
            state["sample_job"] = None
        if state["sampling"]:
            state["sampling"] = False
            state["wait_release"] = False
            _set_dim_suppressed(False)
            try:
                win.attributes("-alpha", 1.0)
            except Exception:
                pass
            if popup_window is not None:
                try:
                    popup_window.attributes("-alpha", 1.0)
                except Exception:
                    pass
            if restore_on_cancel:
                apply_hsv_from_hex(state["sample_prev_hex"])
                update_live_preview(state["sample_prev_hex"])
            draw_eye_btn(False)

    def _poll_eyedropper():
        if not state["sampling"] or color_picker_window is not win:
            return
        l_state = _user32.GetAsyncKeyState(0x01)
        r_state = _user32.GetAsyncKeyState(0x02)
        esc_state = _user32.GetAsyncKeyState(0x1B)
        l_down = bool(l_state & 0x8000)
        l_pressed = bool(l_state & 0x8001)
        r_pressed = bool(r_state & 0x8001)
        esc_pressed = bool(esc_state & 0x8001)

        if state["wait_release"]:
            if not l_down:
                state["wait_release"] = False
        else:
            if esc_pressed or r_pressed:
                stop_eyedropper(restore_on_cancel=True)
                return
            rgb = _sample_cursor_rgb()
            if rgb is not None:
                sampled_hex = _rgb_to_hex(*rgb)
                if sampled_hex != state["hex"]:
                    apply_hsv_from_hex(sampled_hex)
                    update_live_preview(sampled_hex)
            if l_pressed:
                stop_eyedropper(restore_on_cancel=False)
                try:
                    win.focus_force()
                except Exception:
                    pass
                return

        state["sample_job"] = root_window.after(16, _poll_eyedropper)

    def start_eyedropper(e=None):
        if state["sampling"]:
            stop_eyedropper(restore_on_cancel=True)
            return
        _user32.GetAsyncKeyState(0x01)
        _user32.GetAsyncKeyState(0x02)
        _user32.GetAsyncKeyState(0x1B)
        state["sample_prev_hex"] = state["hex"]
        state["sampling"] = True
        state["wait_release"] = True
        _set_dim_suppressed(True)
        draw_eye_btn(True)
        try:
            win.attributes("-alpha", 0.92)
        except Exception:
            pass
        if popup_window is not None:
            try:
                popup_window.attributes("-alpha", 0.85)
            except Exception:
                pass
        state["sample_job"] = root_window.after(16, _poll_eyedropper)

    eye_canvas.bind("<Enter>", lambda e: draw_eye_btn(True))
    eye_canvas.bind("<Leave>", lambda e: draw_eye_btn(False))
    eye_canvas.bind("<Button-1>", start_eyedropper)

    def dismiss_without_apply(e=None):
        stop_eyedropper(restore_on_cancel=False)
        set_accent_color(prev_accent, record_history=False, persist=False)
        close_color_picker()
        if popup_window is not None:
            try:
                popup_window.focus_force()
            except Exception:
                pass

    def apply_and_close(e=None):
        stop_eyedropper(restore_on_cancel=False)
        set_accent_color(state["hex"], record_history=True, persist=True)
        close_color_picker()
        if popup_window is not None:
            try:
                popup_window.focus_force()
            except Exception:
                pass

    apply_w = int(88 * scale)
    apply_canvas = tk.Canvas(controls_row, width=apply_w, height=ctrl_h, bg=PANEL_BG,
                             highlightthickness=0, cursor="hand2")
    apply_canvas.pack(side=tk.RIGHT, padx=(int(6 * scale), 0))

    def draw_apply_btn(hover=False):
        apply_canvas.delete("all")
        col = BTN_BG_HOVER if hover else BTN_BG
        draw_round_rect(apply_canvas, apply_w, ctrl_h, col, radius=6)
        apply_canvas.create_text(apply_w / 2, ctrl_h / 2, text=t("color_apply"),
                                 fill=TEXT_COLOR, font=("Segoe UI", 9), anchor="center")

    apply_canvas.bind("<Enter>", lambda e: draw_apply_btn(True))
    apply_canvas.bind("<Leave>", lambda e: draw_apply_btn(False))
    apply_canvas.bind("<Button-1>", apply_and_close)
    draw_apply_btn(False)

    render_lum()
    render_spectrum()
    update_live_preview(state["hex"])

    win.update_idletasks()
    pw = max(int(310 * scale), win.winfo_reqwidth())
    ph = win.winfo_reqheight()
    wl, wt, wr, wb = _active_monitor_work_area()
    if popup_window is not None:
        px = popup_window.winfo_x()
        py = popup_window.winfo_y()
        pw_popup = popup_window.winfo_width()
        ph_popup = popup_window.winfo_height()
        x_pos = max(wl + 10, min(wr - pw - 10, px + pw_popup - pw))
        if py - ph - 8 >= wt:
            y_pos = py - ph - 8
        elif px - pw - 8 >= wl:
            x_pos = px - pw - 8
            y_pos = max(wt + 10, min(wb - ph - 10, py))
        else:
            y_pos = min(wb - ph - 10, py + ph_popup + 8)
    else:
        x_pos = max(wl + 10, (wr - pw) // 2)
        y_pos = max(wt + 10, (wb - ph) // 2)
    win.geometry(f"{pw}x{ph}+{x_pos}+{y_pos}")

    win.protocol("WM_DELETE_WINDOW", dismiss_without_apply)
    win.bind("<Escape>", dismiss_without_apply)
    win.bind("<Return>", lambda e: None if e.widget is hex_entry else apply_and_close(e))

    win.deiconify()
    win.focus_force()
    _color_opened_at = time.monotonic()

_qr_cache = None

def show_about(icon=None, item=None):
    ui_call(_show_about_ui)

def _show_about_ui():
    global about_window
    if about_window is not None:
        try:
            about_window.focus_force()
            return
        except Exception:
            about_window = None

    scale = _ui_scale()
    win = tk.Toplevel(root_window)
    about_window = win
    win.withdraw()
    win.title(f"Eyedim {APP_VERSION}")
    try:
        win.iconbitmap(_resource_path("icon.ico"))
    except Exception:
        pass
    win.geometry(f"{int(260 * scale)}x{int(304 * scale)}")
    win.attributes("-topmost", True)
    win.resizable(False, False)

    win.update_idletasks()
    try:
        hwnd = _user32.GetParent(win.winfo_id())
        if not hwnd:
            hwnd = win.winfo_id()
        _dwmapi.DwmSetWindowAttribute(
            hwnd, DWMWA_WINDOW_CORNER_PREFERENCE,
            ctypes.byref(ctypes.c_int(2)), ctypes.sizeof(ctypes.c_int))
        _apply_dark_titlebar(hwnd)
    except Exception:
        pass

    screen_width = win.winfo_screenwidth()
    screen_height = win.winfo_screenheight()
    win.geometry(f"+{screen_width // 2 - int(130 * scale)}+{screen_height // 2 - int(152 * scale)}")

    frame = tk.Frame(win, padx=int(12 * scale), pady=int(12 * scale), bg=PANEL_BG)
    win.config(bg=PANEL_BG)
    frame.pack(fill=tk.BOTH, expand=True)

    tk.Label(frame, text=f"Eyedim {APP_VERSION}", font=("Segoe UI", 11, "bold"),
             bg=PANEL_BG).pack(anchor="w")
    tk.Label(frame, text=t("about_desc"), font=("Segoe UI", 8), fg=MUTED_COLOR,
             bg=PANEL_BG, justify="left", wraplength=int(230 * scale)).pack(anchor="w", pady=(2, 6))
    tk.Label(frame, text=t("about_author"), font=("Segoe UI", 8),
             bg=PANEL_BG, justify="left").pack(anchor="w", pady=(0, 4))

    site_row = tk.Frame(frame, bg=PANEL_BG)
    site_row.pack(anchor="w", pady=(0, 4))
    tk.Label(site_row, text=f"{t('about_site')}: ", font=("Segoe UI", 8),
             fg=MUTED_COLOR, bg=PANEL_BG).pack(side="left")
    site_link = tk.Label(site_row, text="proyarik.github.io/eyedim",
                         font=("Segoe UI", 8, "underline"), fg=accent_color,
                         bg=PANEL_BG, cursor="hand2")
    site_link.pack(side="left")
    site_link.bind("<Button-1>", lambda e: webbrowser.open(PROJECT_URL))
    site_link.bind("<Enter>", lambda e: site_link.config(fg=ACCENT_HOVER))
    site_link.bind("<Leave>", lambda e: site_link.config(fg=accent_color))

    tk.Label(frame, text=t("about_license"), font=("Segoe UI", 7), fg=MUTED_COLOR,
             bg=PANEL_BG, justify="left").pack(anchor="w", pady=(0, 6))
    qr_target = (DONATE_URL if (DONATE_URL.startswith("http")
                                and "your-donation-link" not in DONATE_URL)
                 else PROJECT_URL)
    tk.Label(frame, text=t("about_support"), font=("Segoe UI", 8, "bold"),
             bg=PANEL_BG).pack(anchor="w", pady=(2, 2))
    qr_lbl = tk.Label(frame, text="...", font=("Segoe UI", 7),
                      fg=MUTED_COLOR, bg=PANEL_BG)
    qr_lbl.pack()

    def _fit_about():
        if about_window is not win:
            return
        win.update_idletasks()
        pw = max(int(260 * scale), win.winfo_reqwidth())
        ph = max(int(304 * scale), win.winfo_reqheight())
        sw = win.winfo_screenwidth()
        sh = win.winfo_screenheight()
        win.geometry(f"{pw}x{ph}+{max(0, sw // 2 - pw // 2)}+{max(0, sh // 2 - ph // 2)}")

    def show_qr(data):
        if about_window is not win or qr_lbl is None:
            return
        try:
            from PIL import ImageTk
            qr_photo = ImageTk.PhotoImage(Image.open(io.BytesIO(data)))
            qr_lbl.config(image=qr_photo, text="")
            qr_lbl.image = qr_photo
            _fit_about()
        except Exception:
            qr_lbl.config(text="[QR Code Loading Error]", fg="red")

    def fetch_qr():
        global _qr_cache
        try:
            qr_url = ("https://api.qrserver.com/v1/create-qr-code/?size=90x90&data="
                      + urllib.parse.quote(qr_target))
            with urllib.request.urlopen(qr_url, timeout=5) as response:
                _qr_cache = response.read()
        except Exception:
            if qr_lbl is not None:
                ui_call(lambda: about_window is win and
                        qr_lbl.config(text="[QR Code Loading Error]", fg="red"))
            return
        ui_call(show_qr, _qr_cache)

    if _qr_cache:
        show_qr(_qr_cache)
    else:
        threading.Thread(target=fetch_qr, daemon=True).start()

    def on_close():
        global about_window
        about_window = None
        win.destroy()

    win.protocol("WM_DELETE_WINDOW", on_close)
    _fit_about()
    win.deiconify()

def _thumb_photo(diameter, color):
    key = ("thumb", diameter, color)

    def paint(d, k):
        s = diameter * k
        c = s / 2.0
        r = s / 2.0 - 0.6 * k
        d.ellipse([c - r, c - r, c + r, c + r], fill=color)
    return _ui_photo(key, diameter, diameter, paint)

class ThinSlider(tk.Canvas):
    def __init__(self, parent, from_=0, to=100, command=None, initial=0):
        self._scale = _ui_scale()
        super().__init__(parent, height=int(22 * self._scale), bg=PANEL_BG, highlightthickness=0)
        self.from_ = from_
        self.to = to
        self.command = command
        self._value = initial

        self.bind("<Configure>", self.draw)
        self.bind("<Button-1>", self.on_click)
        self.bind("<B1-Motion>", self.on_drag)
        self.bind("<MouseWheel>", self.on_wheel)
        self.bind("<Button-4>", self.on_wheel)
        self.bind("<Button-5>", self.on_wheel)

    def get(self):
        return self._value

    def set(self, val, update_command=True):
        val = max(self.from_, min(self.to, int(val)))
        if val == self._value:
            return
        self._value = val
        self.draw()
        if update_command and self.command:
            self.command(self._value)

    def draw(self, event=None):
        self.delete("all")
        w = self.winfo_width()
        h = self.winfo_height()

        thumb_size = int(12 * self._scale)
        margin = thumb_size // 2 + int(2 * self._scale)
        line_y = h // 2
        inner_w = w - 2 * margin

        if self.to > self.from_ and inner_w > 0:
            pos = margin + (inner_w * (self._value - self.from_) / (self.to - self.from_))
        else:
            pos = margin

        if pos > margin:
            self.create_rectangle(margin, line_y - 1, pos, line_y + 1,
                                  fill=accent_color, outline="")
        if pos < w - margin:
            self.create_rectangle(pos, line_y - 1, w - margin, line_y + 1,
                                  fill=TRACK_COLOR, outline="")

        thumb_px = int(12 * self._scale)
        self.create_image(pos, line_y,
                          image=_thumb_photo(thumb_px, accent_color),
                          anchor="center")
    def _update_from_event(self, event):
        w = self.winfo_width()
        thumb_size = int(12 * self._scale)
        margin = thumb_size // 2 + int(2 * self._scale)
        inner_w = w - 2 * margin
        if inner_w <= 0:
            return
        x = max(margin, min(w - margin, event.x))
        fraction = (x - margin) / inner_w
        val = self.from_ + fraction * (self.to - self.from_)
        self.set(val, update_command=True)

    def on_click(self, event):
        self._update_from_event(event)

    def on_drag(self, event):
        self._update_from_event(event)

    def on_wheel(self, event):
        delta = 1 if event.delta > 0 or event.num == 4 else -1
        self.set(self._value + delta * 3, update_command=True)

MINI_W, MINI_H = 84, 40
mini_map_canvas_ref = None
target_name_ref = None
target_sub_ref = None
all_link_ref = None
_mini_hover_key = None
_mini_hit_boxes = []
_link_hover = False
_monitor_outline_wins = []
_monitor_outline_key = None

def _monitor_position_text(m):
    rects = [x["rect"] for x in MONITORS]
    minx = min(r[0] for r in rects)
    maxx = max(r[2] for r in rects)
    miny = min(r[1] for r in rects)
    maxy = max(r[3] for r in rects)
    cx = (m["rect"][0] + m["rect"][2]) / 2.0
    cy = (m["rect"][1] + m["rect"][3]) / 2.0
    if (maxx - minx) > (maxy - miny):
        return t("pos_left") if cx < (minx + maxx) / 2.0 else t("pos_right")
    return t("pos_top") if cy < (miny + maxy) / 2.0 else t("pos_bottom")

def _target_name():
    if target == "all":
        return t("target_all")
    m = MONITOR_BY_KEY.get(target) or {}
    return t("target_mon").format(m.get("index", 0) + 1)

def _target_subtitle():
    if target == "all":
        return t("target_all_sub")
    m = MONITOR_BY_KEY.get(target) or {}
    name = m.get("name") or "Display"
    return f"{name} · {_monitor_position_text(m)}"

def _mini_map_boxes(cw, ch):
    if not MONITORS:
        return []
    if len(MONITORS) > 2:
        pad = 2.0
        gap = 4.0
        cols = 2
        rows = (len(MONITORS) + 1) // 2
        cell_w = max(1.0, (cw - 2 * pad - (cols - 1) * gap) / cols)
        cell_h = max(1.0, (ch - 2 * pad - (rows - 1) * gap) / rows)
        out = []
        for i, m in enumerate(MONITORS):
            row = i // cols
            col = i % cols
            if len(MONITORS) % 2 == 1 and i == len(MONITORS) - 1:
                x = (cw - cell_w) / 2.0
            else:
                x = pad + col * (cell_w + gap)
            y = pad + row * (cell_h + gap)
            out.append((m, x, y, x + cell_w, y + cell_h))
        return out
    minx = min(m["rect"][0] for m in MONITORS)
    miny = min(m["rect"][1] for m in MONITORS)
    maxx = max(m["rect"][2] for m in MONITORS)
    maxy = max(m["rect"][3] for m in MONITORS)
    spanx = max(1, maxx - minx)
    spany = max(1, maxy - miny)
    pad = 2.0
    scale = min((cw - 2 * pad) / spanx, (ch - 2 * pad) / spany)
    offx = (cw - spanx * scale) / 2.0
    offy = (ch - spany * scale) / 2.0
    out = []
    for m in MONITORS:
        l, t, r, b = m["rect"]
        out.append((m, offx + (l - minx) * scale, offy + (t - miny) * scale,
                    offx + (r - minx) * scale, offy + (b - miny) * scale))
    return out

def _canvas_round_rect(c, x0, y0, x1, y1, r, fill, outline="", width=1, tags=()):
    r = max(0.5, min(r, (x1 - x0) / 2.0, (y1 - y0) / 2.0))
    pts = [x0 + r, y0, x1 - r, y0, x1, y0, x1, y0 + r, x1, y1 - r, x1, y1,
           x1 - r, y1, x0 + r, y1, x0, y1, x0, y1 - r, x0, y0 + r, x0, y0]
    return c.create_polygon(pts, smooth=True, fill=fill, outline=outline,
                            width=width, tags=tags)

def _monitor_photo(m, bw, bh, active, hover):
    s = _ui_scale()
    key = ("mon", m["key"], int(round(bw)), int(round(bh)), active, hover, accent_color)

    def paint(d, k):
        bw_k, bh_k = bw * k, bh * k
        aspect = (m["rect"][2] - m["rect"][0]) / float(max(1, m["rect"][3] - m["rect"][1]))
        stand_h = max(4.0, bh * 0.24) * k
        avail_h = max(4.0, bh - stand_h / k - 0.5) * k
        body_w = min(bw * 0.95, (avail_h / k) * aspect) * k
        body_h = body_w / aspect
        if body_h > avail_h:
            body_h = avail_h
            body_w = body_h * aspect
        cx = bw_k / 2.0
        x0, x1 = cx - body_w / 2.0, cx + body_w / 2.0
        y0 = (bh - stand_h / k - body_h / k) / 2.0 * k
        if y0 < 0:
            y0 = 0.0
        y1 = y0 + body_h
        base_y = bh_k - 1.2 * k

        if active:
            outline = accent_color
            screen = MONITOR_ACTIVE_SCREEN
            number = MONITOR_ACTIVE_NUMBER
            ring = 1.5 * k
        elif hover:
            outline = accent_color
            screen = MONITOR_HOVER_SCREEN
            number = accent_color
            ring = 1.3 * k
        else:
            outline = MONITOR_OUTLINE
            screen = MONITOR_SCREEN
            number = MONITOR_NUMBER
            ring = 1.1 * k

        stand_col = MONITOR_STAND
        base_w = max(6.0, body_w / k * 0.55) * k
        d.rounded_rectangle([cx - base_w / 2.0, base_y - 1.8 * k,
                             cx + base_w / 2.0, base_y + 0.4 * k],
                            radius=1.0 * k, fill=stand_col)
        neck_w = max(1.8, body_w / k * 0.08) * k
        d.polygon([(cx - neck_w, y1 - 0.8 * k), (cx + neck_w, y1 - 0.8 * k),
                   (cx + neck_w * 1.5, base_y - 1.8 * k),
                   (cx - neck_w * 1.5, base_y - 1.8 * k)], fill=stand_col)

        radius = max(1.2, min(2.6, body_h / k * 0.13)) * k
        d.rounded_rectangle([x0, y0, x1, y1], radius=radius,
                            fill=MONITOR_BODY, outline=outline,
                            width=max(1, int(round(ring))))
        inset_x = max(1.0, body_w / k * 0.045) * k
        inset_top = max(1.0, body_h / k * 0.07) * k
        inset_bottom = max(2.0, body_h / k * 0.18) * k
        d.rounded_rectangle([x0 + inset_x, y0 + inset_top,
                             x1 - inset_x, y1 - inset_bottom],
                            radius=max(0.6 * k, radius * 0.45), fill=screen)
        if body_w / k >= 14 and body_h / k >= 10:
            fnt = _ui_font(max(8, 9 * s) * k)
            d.text((cx, (y0 + inset_top + y1 - inset_bottom) / 2.0),
                   str(m.get("index", 0) + 1), font=fnt, fill=number, anchor="mm")
    return _ui_photo(key, bw, bh, paint)

def _draw_mini_map(canvas=None, width=None, height=None):
    global _mini_hit_boxes
    c = canvas if canvas is not None else mini_map_canvas_ref
    if c is None:
        return
    try:
        cw = width or c.winfo_width()
        ch = height or c.winfo_height()
        if cw <= 1 or ch <= 1:
            s = _ui_scale()
            cw, ch = int(MINI_W * s), int(MINI_H * s)
        c.delete("all")
        _mini_hit_boxes = []
        for m, x0, y0, x1, y1 in _mini_map_boxes(cw, ch):
            active = (target == "all" or target == m["key"])
            hover = (_mini_hover_key == m["key"]) and not active
            bw = max(1, int(round(x1 - x0)))
            bh = max(1, int(round(y1 - y0)))
            photo = _monitor_photo(m, bw, bh, active, hover)
            c.create_image(round(x0), round(y0), image=photo,
                           anchor="nw", tags=("mon", m["key"]))
            _mini_hit_boxes.append((m, x0, y0, x1, y1))
    except Exception:
        pass

def _all_link_photo(w, h, active, hover):
    s = _ui_scale()
    n = len(MONITORS)
    key = ("link", w, h, active, hover, accent_color, n)

    def paint(d, k):
        col = accent_color if (active or hover) else LINK_INACTIVE
        soft = LINK_ACTIVE_SOFT if active else (LINK_HOVER_SOFT if hover else LINK_SOFT)
        lw = max(1, int(round(1.4 * s * k)))

        def U(v):
            return v * s * k

        pad = 1.5
        gap = 4.0 if n <= 2 else 3.0
        ww = max(6.0, (44 - 2 * pad - (n - 1) * gap) / n)
        hh = min(11.0, ww * 0.62)
        if hh < ww * 0.62:
            ww = hh / 0.62
        total = n * ww + (n - 1) * gap
        start = (44 - total) / 2.0
        y0 = 2.5
        body_bottom = y0 + hh
        stand_h = 2.0
        xs = [start + i * (ww + gap) for i in range(max(1, n))]
        centers = [(x + ww / 2.0, body_bottom + stand_h) for x in xs]

        for i in range(max(0, n - 1)):
            x1, y1 = centers[i]
            x2, y2 = centers[i + 1]
            mid_x = (x1 + x2) / 2.0
            d.line([U(x1), U(y1), U(mid_x), U(max(y1, y2) + 3.2), U(x2), U(y2)],
                   fill=col, width=lw, joint="curve")
        if n > 1:
            x1, y1 = centers[0]
            d.line([U(x1), U(y1), U(x1 - 4.0), U(y1 + 3.2),
                    U(x1 - 2.2), U(y1 + 4.8)], fill=col, width=lw, joint="curve")
            x2, y2 = centers[-1]
            d.line([U(x2), U(y2), U(x2 + 4.0), U(y2 + 3.2),
                    U(x2 + 2.2), U(y2 + 4.8)], fill=col, width=lw, joint="curve")

        for x in xs[:n]:
            x0 = U(x)
            yy0 = U(y0)
            bw = U(ww)
            bh = U(hh)
            d.rounded_rectangle([x0, yy0, x0 + bw, yy0 + bh],
                                radius=U(1.3), fill=MONITOR_BODY, outline=col,
                                width=max(1, int(round(s * k))))
            d.rounded_rectangle([x0 + U(1.0), yy0 + U(1.0),
                                 x0 + bw - U(1.0), yy0 + bh - U(2.0)],
                                radius=U(0.7), fill=soft)
            d.line([x0 + bw / 2.0, yy0 + bh, x0 + bw / 2.0, U(body_bottom + stand_h)],
                   fill=col, width=lw)
            d.line([x0 + bw * 0.32, U(body_bottom + stand_h),
                    x0 + bw * 0.68, U(body_bottom + stand_h)],
                   fill=col, width=lw)
    return _ui_photo(key, w, h, paint)

def _draw_all_link(canvas=None):
    c = canvas if canvas is not None else all_link_ref
    if c is None:
        return
    try:
        c.delete("all")
        s = _ui_scale()
        w = int(round(44 * s))
        h = int(round(30 * s))
        active = (target == "all")
        c.create_image(0, 0, image=_all_link_photo(w, h, active, _link_hover),
                       anchor="nw")
    except Exception:
        pass

def _on_link_enter(event):
    global _link_hover
    _link_hover = True
    _draw_all_link()

def _on_link_leave(event):
    global _link_hover
    _link_hover = False
    _draw_all_link()

def _hide_monitor_outline():
    global _monitor_outline_key
    _monitor_outline_key = None
    wins = _monitor_outline_wins[:]
    _monitor_outline_wins.clear()
    for w in wins:
        try:
            w.destroy()
        except Exception:
            pass

def _show_monitor_outline(m):
    global _monitor_outline_key
    if not m:
        return
    if _monitor_outline_key == m["key"]:
        return
    _hide_monitor_outline()
    _monitor_outline_key = m["key"]
    l, t, r, b = m["rect"]
    th = 3
    for box in ((l, t, r, t + th), (l, b - th, r, b),
                (l, t, l + th, b), (r - th, t, r, b)):
        try:
            w = tk.Toplevel(root_window)
            w.overrideredirect(True)
            w.attributes("-topmost", True)
            w.configure(bg=accent_color)
            w.geometry(f"{box[2] - box[0]}x{box[3] - box[1]}+{box[0]}+{box[1]}")
            hwnd = _dim_root_hwnd(w) or w.winfo_id()
            SWP_NOACTIVATE = 0x0010
            SWP_NOMOVE = 0x0002
            SWP_NOSIZE = 0x0001
            GWL_EXSTYLE = -20
            WS_EX_TRANSPARENT = 0x00000020
            WS_EX_TOOLWINDOW = 0x00000080
            WS_EX_NOACTIVATE = 0x08000000
            try:
                hwnd_value = wintypes.HWND(int(hwnd))
                get_long = _GetWindowLong or _user32.GetWindowLongW
                set_long = _SetWindowLong or _user32.SetWindowLongW
                ex = get_long(hwnd_value, GWL_EXSTYLE)
                set_long(
                    hwnd_value, GWL_EXSTYLE,
                    ex | WS_EX_TRANSPARENT | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE)
            except Exception:
                pass
            _user32.SetWindowPos(
                wintypes.HWND(int(hwnd)), HWND_TOPMOST, 0, 0, 0, 0,
                SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE)
            _monitor_outline_wins.append(w)
        except Exception:
            pass

def _map_key_under(event):
    for m, x0, y0, x1, y1 in _mini_hit_boxes:
        if x0 <= event.x <= x1 and y0 <= event.y <= y1:
            return m["key"]
    return None

def _on_map_motion(event):
    global _mini_hover_key
    key = _map_key_under(event)
    if key and key not in MONITOR_BY_KEY:
        _draw_mini_map()
        key = _map_key_under(event)
    if key != _mini_hover_key:
        _mini_hover_key = key
        _draw_mini_map()
    if key:
        _show_monitor_outline(MONITOR_BY_KEY.get(key))
    else:
        _hide_monitor_outline()

def _on_map_leave(event):
    global _mini_hover_key
    if _mini_hover_key is not None:
        _mini_hover_key = None
        _draw_mini_map()
    _hide_monitor_outline()

def _on_map_click(event):
    key = _map_key_under(event)
    if not key:
        return
    _set_target("all" if key == target else key)

def _redraw_header_icons():
    _draw_all_link()
    _draw_mini_map()

def _refresh_target_ui():
    show_text = (target != "all")
    if target_name_ref is not None:
        try:
            target_name_ref.config(text=_target_name())
            if show_text:
                target_name_ref.pack(anchor="w")
            else:
                target_name_ref.pack_forget()
        except Exception:
            pass
    if target_sub_ref is not None:
        try:
            target_sub_ref.config(text=_target_subtitle())
            if show_text:
                target_sub_ref.pack(anchor="w")
            else:
                target_sub_ref.pack_forget()
        except Exception:
            pass
    _draw_all_link()
    _draw_mini_map()

def _set_target(new_target):
    global target, current_brightness, current_night_light, current_contrast
    global preset_active, preset_snapshot, current_dim, dim_all
    if new_target != "all" and new_target not in monitor_values:
        new_target = "all"
    restored = False
    with _monitor_lock:
        if preset_snapshot is not None:
            all_values[:] = preset_snapshot["all"]
            for key, vals in preset_snapshot["monitors"].items():
                if key in monitor_values:
                    monitor_values[key] = list(vals)
            for key, val in preset_snapshot.get("dim_monitors", {}).items():
                if key in dim_values:
                    dim_values[key] = val
            dim_all = preset_snapshot.get("dim_all", dim_all)
            preset_active = False
            preset_snapshot = None
            restored = True
        target = new_target
        current_brightness, current_night_light, current_contrast = target_values()
        current_dim = target_dim()
    if restored:
        sync_desired_values()
        enqueue_brightness(None, force=True)
        request_gamma_static()
        _apply_dim_overlays()
    update_popup_labels_and_sliders()
    _refresh_target_ui()
    update_tray_icon()
    schedule_save()

_dim_windows = {}
_dim_suppressed = False

def _dim_root_hwnd(w):
    try:
        child = w.winfo_id()
        u = _user32
        u.GetAncestor.restype = wintypes.HWND
        u.GetAncestor.argtypes = [wintypes.HWND, ctypes.c_uint]
        root = u.GetAncestor(child, 2)  # GA_ROOT
        return root or child
    except Exception:
        return None

def _make_click_through(hwnd):
    if not hwnd:
        return
    try:
        u = _user32
        GWL_EXSTYLE = -20
        WS_EX_LAYERED = 0x00080000
        WS_EX_TRANSPARENT = 0x00000020
        WS_EX_TOOLWINDOW = 0x00000080
        WS_EX_NOACTIVATE = 0x08000000
        hwnd_value = wintypes.HWND(int(hwnd))
        get_long = _GetWindowLong or u.GetWindowLongW
        set_long = _SetWindowLong or u.SetWindowLongW
        ex = get_long(hwnd_value, GWL_EXSTYLE)
        set_long(
            hwnd_value, GWL_EXSTYLE,
            ex | WS_EX_LAYERED | WS_EX_TRANSPARENT |
            WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE)
        u.SetWindowPos(
            hwnd_value, HWND_TOP, 0, 0, 0, 0,
            0x0002 | 0x0001 | 0x0004 | 0x0020 | 0x0010)
    except Exception:
        pass

def _create_dim_window(m):
    w = tk.Toplevel(root_window)
    l, t, r, b = m["rect"]
    w.overrideredirect(True)
    w.configure(bg="black")
    w.geometry(f"{r - l}x{b - t}+{l}+{t}")
    w.attributes("-topmost", True)
    w.attributes("-alpha", 0.0)
    w.update_idletasks()
    _make_click_through(_dim_root_hwnd(w))
    return w

def _raise_popup_above_dim():
    if popup_window is not None:
        try:
            hwnd = _user32.GetParent(popup_window.winfo_id())
            if not hwnd:
                hwnd = popup_window.winfo_id()
            _user32.SetWindowPos(
                wintypes.HWND(int(hwnd)), HWND_TOPMOST,
                0, 0, 0, 0, 0x0002 | 0x0001 | 0x0010)
        except Exception:
            pass

def _apply_dim_overlays():
    for m in MONITORS:
        w = _dim_windows.get(m["key"])
        if w is None:
            continue
        pct = 0 if _dim_suppressed else dim_values.get(m["key"], 0)
        try:
            w.attributes("-alpha", _dim_alpha(pct))
            _make_click_through(_dim_root_hwnd(w))
        except Exception:
            pass

def _rebuild_dim_overlays():
    keys = {m["key"] for m in MONITORS}
    for k in list(_dim_windows):
        if k not in keys:
            w = _dim_windows.pop(k)
            try:
                w.destroy()
            except Exception:
                pass
    for m in MONITORS:
        l, t, r, b = m["rect"]
        w = _dim_windows.get(m["key"])
        if w is not None and w.winfo_exists():
            try:
                w.geometry(f"{r - l}x{b - t}+{l}+{t}")
            except Exception:
                pass
            continue
        try:
            _dim_windows[m["key"]] = _create_dim_window(m)
        except Exception:
            pass
    _apply_dim_overlays()
    _raise_popup_above_dim()

def _set_dim_suppressed(flag):
    global _dim_suppressed
    _dim_suppressed = bool(flag)
    _apply_dim_overlays()

def _reset_dim():
    global dim_all, current_dim
    # Resetting dim is a manual change: leave preset mode first (this also
    # restores the preset snapshot), then zero every monitor.
    _commit_user_mode()
    with _monitor_lock:
        dim_all = 0
        for k in dim_values:
            dim_values[k] = 0
    current_dim = 0
    _apply_dim_overlays()
    update_popup_labels_and_sliders()
    update_tray_icon()
    schedule_save()

def _write_target_dim(val):
    global dim_all
    with _monitor_lock:
        if target == "all":
            dim_all = val
            for k in list(dim_values):
                dim_values[k] = val
        elif target in dim_values:
            dim_values[target] = val

def set_dim(val):
    global current_dim
    current_dim = max(0, min(100, int(val)))
    _write_target_dim(current_dim)
    _commit_user_mode()
    _apply_dim_overlays()
    update_tray_icon()
    update_popup_labels_and_sliders()

def _popup_key(event):
    if event.keysym == "Escape":
        close_popup()
        return "break"
    if event.keysym.lower() == "q" and (event.state & 0x4) and (event.state & 0x1):
        quit_app(None, None)
        return "break"
    if event.keysym == "0":
        _set_target("all")
        return "break"
    if event.keysym.isdigit():
        idx = int(event.keysym) - 1
        if 0 <= idx < len(MONITORS):
            _set_target(MONITORS[idx]["key"])
            return "break"
    return None

def show_popup(icon=None, item=None):
    ui_call(_show_popup_ui)

def _show_test_launcher():
    global test_launcher_window
    if test_launcher_window is not None:
        try:
            test_launcher_window.lift()
            test_launcher_window.focus_force()
        except Exception:
            pass
        return
    scale = _ui_scale()
    win = tk.Toplevel(root_window)
    test_launcher_window = win
    win.title("Eyedim")
    try:
        win.iconbitmap(_resource_path("icon.ico"))
    except Exception:
        pass
    win.configure(bg=PANEL_BG)
    win.attributes("-topmost", True)
    win.after(1500, lambda: _drop_launcher_topmost())
    sw = win.winfo_screenwidth()
    sh = win.winfo_screenheight()
    ww, hh = int(270 * scale), int(250 * scale)
    win.geometry(f"{ww}x{hh}+{(sw - ww) // 2}+{(sh - hh) // 2}")
    win.protocol("WM_DELETE_WINDOW", lambda: quit_app(None, None))

    frame = tk.Frame(win, bg=PANEL_BG, padx=int(14 * scale), pady=int(12 * scale))
    frame.pack(fill=tk.BOTH, expand=True)
    tk.Label(frame, text="Eyedim", font=("Segoe UI", 13, "bold"),
             fg=TEXT_COLOR, bg=PANEL_BG).pack(anchor="w")
    hint = ("Управление яркостью, ночным светом и контрастом.") if LANG == "ru" else \
           ("Brightness, night light and contrast controls.")
    tk.Label(frame, text=hint, font=("Segoe UI", 8), fg=MUTED_COLOR, bg=PANEL_BG,
             justify="left", anchor="w", wraplength=int(230 * scale)).pack(anchor="w", pady=(2, 8))

    def make_button(text, command):
        b = tk.Button(frame, text=text, command=command, anchor="w",
                      font=("Segoe UI", 9), relief="flat", bd=0,
                      padx=int(8 * scale), pady=int(3 * scale),
                      fg=TEXT_COLOR, bg=BTN_BG,
                      activeforeground=TEXT_COLOR, activebackground=BTN_BG_HOVER,
                      cursor="hand2")
        b.pack(fill=tk.X, pady=int(2 * scale))
        return b

    make_button("Настройки" if LANG == "ru" else "Settings", show_popup)
    make_button("О программе" if LANG == "ru" else "About", show_about)
    make_button("Проверка матрицы" if LANG == "ru" else "Test Display Panel", show_panel_test)
    make_button(t("menu_theme_dark" if THEME == "light" else "menu_theme_light"),
                lambda: toggle_theme(None, None))
    make_button("Выход" if LANG == "ru" else "Exit", lambda: quit_app(None, None))
    try:
        win.deiconify()
        win.lift()
        win.focus_force()
    except Exception:
        pass
    _tray_debug("test launcher shown")

def _drop_launcher_topmost():
    if test_launcher_window is not None:
        try:
            test_launcher_window.attributes("-topmost", False)
        except Exception:
            pass

def _refresh_test_launcher():
    global test_launcher_window
    if test_launcher_window is None:
        return
    try:
        test_launcher_window.destroy()
    except Exception:
        pass
    test_launcher_window = None
    _show_test_launcher()


def _show_popup_ui():
    global popup_window, brightness_slider_ref, night_slider_ref, contrast_slider_ref
    global brightness_label_ref, night_label_ref, contrast_label_ref
    global mode_btn_redraw_ref, palette_btn_redraw_ref
    global mini_map_canvas_ref, target_name_ref, target_sub_ref, all_link_ref
    global _popup_refresh_ref, _popup_icons_ref
    global dim_slider_ref, dim_label_ref
    global _popup_opened_at
    if popup_window is not None:
        close_popup()
        return
    _destroy_orphan_popups()
    if time.monotonic() - _last_popup_close_at < 0.3:
        return

    close_about()

    scale = _ui_scale()
    pw = int(round(POPUP_W * scale))
    ph = int(round(popup_height() * scale))

    win = tk.Toplevel(root_window)
    popup_window = win
    win._is_eyedim_popup = True
    win.title(t("window_title"))
    win.geometry(f"{pw}x{ph}")
    win.attributes("-topmost", True)
    win.resizable(False, False)
    win.overrideredirect(True)

    win.update_idletasks()
    try:
        hwnd = _user32.GetParent(win.winfo_id())
        if not hwnd:
            hwnd = win.winfo_id()
        _dwmapi.DwmSetWindowAttribute(
            hwnd, DWMWA_WINDOW_CORNER_PREFERENCE,
            ctypes.byref(ctypes.c_int(2)), ctypes.sizeof(ctypes.c_int))
    except Exception:
        pass

    x_pos, y_pos = _popup_screen_position(pw, ph)
    win.geometry(f"+{x_pos}+{y_pos}")

    frame = tk.Frame(win, padx=int(16 * scale), pady=int(14 * scale), bg=PANEL_BG)
    win.config(bg=PANEL_BG)
    frame.pack(fill=tk.BOTH, expand=True)
    frame.columnconfigure(1, weight=1)

    head = tk.Frame(frame, bg=PANEL_BG)
    head.grid(row=0, column=0, columnspan=4, sticky="ew", pady=(0, int(4 * scale)))

    mini_map_canvas_ref = tk.Canvas(head, width=int(MINI_W * scale),
                                    height=int(MINI_H * scale), bg=PANEL_BG,
                                    highlightthickness=0, cursor="hand2")
    mini_map_canvas_ref.pack(side="left")
    mini_map_canvas_ref.bind("<Button-1>", _on_map_click)
    mini_map_canvas_ref.bind("<Motion>", _on_map_motion)
    mini_map_canvas_ref.bind("<Leave>", _on_map_leave)

    text_box = tk.Frame(head, bg=PANEL_BG)
    text_box.pack(side="left", padx=(int(9 * scale), 0), fill="y")
    target_name_ref = tk.Label(text_box, text=_target_name(),
                               font=("Segoe UI", 9, "bold"), fg=TEXT_COLOR,
                               bg=PANEL_BG, anchor="w", justify="left")
    target_name_ref.pack(anchor="w")
    target_sub_ref = tk.Label(text_box, text=_target_subtitle(),
                              font=("Segoe UI", 7), fg=MUTED_COLOR,
                              bg=PANEL_BG, anchor="w", justify="left")
    target_sub_ref.pack(anchor="w")

    all_link_ref = tk.Canvas(head, width=int(44 * scale), height=int(30 * scale),
                             bg=PANEL_BG, highlightthickness=0, cursor="hand2")
    all_link_ref.pack(side="right")
    all_link_ref.bind("<Button-1>", lambda e: _set_target("all"))
    all_link_ref.bind("<Enter>", _on_link_enter)
    all_link_ref.bind("<Leave>", _on_link_leave)

    _popup_refresh_ref = _refresh_target_ui
    _popup_icons_ref = _redraw_header_icons
    win.bind("<Key>", _popup_key)

    canvas_sun = tk.Canvas(frame, width=int(26 * scale), height=int(22 * scale),
                           bg=PANEL_BG, highlightthickness=0)
    canvas_sun.grid(row=1, column=0, sticky="w", padx=(0, int(4 * scale)))
    draw_vector_sun(canvas_sun, int(13 * scale), int(11 * scale))
    _attach_tooltip(canvas_sun, t("tooltip_brightness"))

    brightness_slider_ref = ThinSlider(frame, from_=0, to=100,
                                       command=set_brightness, initial=current_brightness)
    brightness_slider_ref.grid(row=1, column=1, columnspan=2, sticky="ew",
                               padx=(0, int(6 * scale)))

    brightness_label_ref = tk.Label(frame, text=f"{current_brightness}",
                                    font=("Segoe UI", 10), fg=TEXT_COLOR,
                                    bg=PANEL_BG, width=4, anchor="e")
    brightness_label_ref.grid(row=1, column=3, sticky="e")

    canvas_moon = tk.Canvas(frame, width=int(26 * scale), height=int(22 * scale),
                            bg=PANEL_BG, highlightthickness=0)
    canvas_moon.grid(row=2, column=0, sticky="w", padx=(0, int(4 * scale)),
                     pady=(int(2 * scale), 0))
    draw_vector_moon(canvas_moon, int(13 * scale), int(11 * scale), bg=PANEL_BG)
    _attach_tooltip(canvas_moon, t("tooltip_night_light"))

    night_slider_ref = ThinSlider(frame, from_=0, to=100,
                                  command=set_night_light, initial=current_night_light)
    night_slider_ref.grid(row=2, column=1, columnspan=2, sticky="ew",
                          padx=(0, int(6 * scale)), pady=(int(2 * scale), 0))

    night_label_ref = tk.Label(frame, text=f"{current_night_light}",
                               font=("Segoe UI", 10), fg=TEXT_COLOR,
                               bg=PANEL_BG, width=4, anchor="e")
    night_label_ref.grid(row=2, column=3, sticky="e", pady=(int(2 * scale), 0))

    canvas_dim = tk.Canvas(frame, width=int(26 * scale), height=int(22 * scale),
                           bg=PANEL_BG, highlightthickness=0)
    canvas_dim.grid(row=3, column=0, sticky="w", padx=(0, int(4 * scale)),
                    pady=(int(2 * scale), 0))
    draw_vector_dim(canvas_dim, int(13 * scale), int(11 * scale))
    _attach_tooltip(canvas_dim, t("tooltip_dim_overlay"))

    dim_slider_ref = ThinSlider(frame, from_=0, to=100,
                                command=set_dim, initial=current_dim)
    dim_slider_ref.grid(row=3, column=1, columnspan=2, sticky="ew",
                        padx=(0, int(6 * scale)), pady=(int(2 * scale), 0))

    dim_label_ref = tk.Label(frame, text=f"{current_dim}",
                             font=("Segoe UI", 10), fg=TEXT_COLOR,
                             bg=PANEL_BG, width=4, anchor="e")
    dim_label_ref.grid(row=3, column=3, sticky="e", pady=(int(2 * scale), 0))

    canvas_contrast = tk.Canvas(frame, width=int(26 * scale), height=int(22 * scale),
                                bg=PANEL_BG, highlightthickness=0)
    canvas_contrast.grid(row=4, column=0, sticky="w", padx=(0, int(4 * scale)),
                         pady=(int(2 * scale), 0))
    draw_vector_contrast(canvas_contrast, int(13 * scale), int(11 * scale))
    _attach_tooltip(canvas_contrast, t("tooltip_contrast"))

    contrast_slider_ref = ThinSlider(frame, from_=0, to=100,
                                     command=set_contrast, initial=current_contrast)
    contrast_slider_ref.grid(row=4, column=1, columnspan=2, sticky="ew",
                             padx=(0, int(6 * scale)), pady=(int(2 * scale), 0))

    contrast_label_ref = tk.Label(frame, text=f"{current_contrast}",
                                  font=("Segoe UI", 10), fg=TEXT_COLOR,
                                  bg=PANEL_BG, width=4, anchor="e")
    contrast_label_ref.grid(row=4, column=3, sticky="e", pady=(int(2 * scale), 0))

    btn_canvas = tk.Canvas(frame, height=int(30 * scale), bg=PANEL_BG,
                           highlightthickness=0, cursor="hand2")
    btn_canvas.grid(row=5, column=0, columnspan=2, sticky="ew",
                    padx=(0, int(6 * scale)), pady=(int(8 * scale), 0))

    def current_bg():
        return BTN_BG

    def current_hover_bg():
        return BTN_BG_HOVER

    def draw_rounded_btn(bg_col):
        btn_canvas.delete("all")
        w = btn_canvas.winfo_width()
        h = btn_canvas.winfo_height()
        if w <= 1:
            w = int(196 * scale)
        if h <= 1:
            h = int(30 * scale)

        draw_round_rect(btn_canvas, w, h, bg_col)

        label = t("mode_default") if preset_active else t("mode_user")
        btn_canvas.create_text(w / 2, h / 2, text=label,
                               fill=TEXT_COLOR, font=("Segoe UI", 9),
                               anchor="center")

    btn_canvas.bind("<Configure>", lambda e: draw_rounded_btn(current_bg()))
    btn_canvas.bind("<Enter>", lambda e: draw_rounded_btn(current_hover_bg()))
    btn_canvas.bind("<Leave>", lambda e: draw_rounded_btn(current_bg()))

    def on_btn_click(e):
        toggle_preset()
        draw_rounded_btn(current_bg())

    btn_canvas.bind("<Button-1>", on_btn_click)
    mode_btn_redraw_ref = lambda: draw_rounded_btn(current_bg())

    pal_canvas = tk.Canvas(frame, width=int(30 * scale), height=int(30 * scale),
                           bg=PANEL_BG, highlightthickness=0, cursor="hand2")
    pal_canvas.grid(row=5, column=2, sticky="e", padx=(0, int(6 * scale)),
                    pady=(int(8 * scale), 0))

    def draw_palette_btn(hover=False):
        pal_canvas.delete("all")
        col = BTN_BG_HOVER if hover else BTN_BG
        draw_round_rect(pal_canvas, int(30 * scale), int(30 * scale), col)
        draw_vector_palette(pal_canvas, int(15 * scale), int(15 * scale),
                            dot_color=accent_color)

    def on_pick_color(e=None):
        if popup_window is not win:
            return
        open_color_picker()

    pal_canvas.bind("<Enter>", lambda e: draw_palette_btn(True))
    pal_canvas.bind("<Leave>", lambda e: draw_palette_btn(False))
    pal_canvas.bind("<Button-1>", on_pick_color)
    palette_btn_redraw_ref = lambda: draw_palette_btn(False)

    tog_canvas = tk.Canvas(frame, width=int(30 * scale), height=int(30 * scale),
                           bg=PANEL_BG, highlightthickness=0, cursor="hand2")
    tog_canvas.grid(row=5, column=3, sticky="e", pady=(int(8 * scale), 0))
    contrast_row_widgets = (canvas_contrast, contrast_slider_ref, contrast_label_ref)

    def draw_toggle(hover=False):
        tog_canvas.delete("all")
        if show_contrast:
            col = ACCENT_SOFT_HOVER if hover else ACCENT_SOFT
        else:
            col = BTN_BG_HOVER if hover else BTN_BG
        draw_round_rect(tog_canvas, int(30 * scale), int(30 * scale), col)
        draw_vector_contrast(tog_canvas, int(15 * scale), int(15 * scale))

    def apply_contrast_visibility():
        for wdg in contrast_row_widgets:
            if show_contrast:
                wdg.grid()
            else:
                wdg.grid_remove()
        h = int(round(popup_height() * scale))
        x_pos, y_pos = _popup_screen_position(pw, h)
        win.geometry(f"{pw}x{h}+{x_pos}+{y_pos}")
        draw_toggle()
        draw_palette_btn()

    def on_toggle_contrast(e=None):
        global show_contrast
        show_contrast = not show_contrast
        restore_gamma_for_all_monitors()
        update_tray_icon()
        schedule_save()
        apply_contrast_visibility()

    tog_canvas.bind("<Enter>", lambda e: draw_toggle(True))
    tog_canvas.bind("<Leave>", lambda e: draw_toggle(False))
    tog_canvas.bind("<Button-1>", on_toggle_contrast)
    _attach_tooltip(tog_canvas, t("tooltip_contrast"))
    apply_contrast_visibility()

    _refresh_target_ui()
    update_popup_labels_and_sliders()
    _popup_opened_at = time.monotonic()
    win.focus_force()
    _raise_popup_above_dim()
    _fade_in_window(win)
    _start_mouse_watch()

PANEL_TEST_SOLIDS = [(0, 0, 0), (255, 255, 255), (255, 0, 0),
                     (0, 255, 0), (0, 0, 255), (128, 128, 128)]
PANEL_TEST_HINT_MS = 2500

def _grid_lines(draw, w, h, cell, color):
    cx, cy = w // 2, h // 2
    for x in range(cx % cell, w, cell):
        draw.line([(x, 0), (x, h - 1)], fill=color)
    for y in range(cy % cell, h, cell):
        draw.line([(0, y), (w - 1, y)], fill=color)

def render_grid(w, h, divisor=1):
    img = Image.new("RGB", (w, h), (0, 0, 0))
    d = ImageDraw.Draw(img)
    coarse = max(8, round(min(w, h) / 12))
    _grid_lines(d, w, h, max(4, coarse // divisor), (255, 255, 255))
    edge = max(2, round(w / 960))
    d.rectangle([0, 0, w - 1, h - 1], outline=(255, 255, 255), width=edge)
    cx, cy = w // 2, h // 2
    d.line([(cx, 0), (cx, h - 1)], fill=(255, 255, 255), width=edge)
    d.line([(0, cy), (w - 1, cy)], fill=(255, 255, 255), width=edge)
    return img

def render_test_card(w, h):
    img = Image.new("RGB", (w, h), (60, 60, 60))
    d = ImageDraw.Draw(img)
    _grid_lines(d, w, h, max(8, round(min(w, h) / 10)), (232, 232, 232))
    cell = max(8, round(min(w, h) / 10))
    line_w = max(1, cell // 20)
    cr = round(cell * 0.9)
    for x, y in ((cr * 1.3, cr * 1.3), (w - cr * 1.3, cr * 1.3),
                 (cr * 1.3, h - cr * 1.3), (w - cr * 1.3, h - cr * 1.3)):
        d.ellipse([x - cr, y - cr, x + cr, y + cr], outline=(255, 255, 255), width=line_w)

    R = round(min(w, h) * 0.44)
    S = 2 * R
    inner = Image.new("RGB", (S, S), (26, 26, 26))
    di = ImageDraw.Draw(inner)
    band = S / 6

    def box(x0, y0, x1, y1, fill):
        di.rectangle([round(x0), round(y0), round(x1) - 1, round(y1) - 1], fill=fill)

    bars = [(255, 255, 255), (255, 255, 0), (0, 255, 255), (0, 255, 0),
            (255, 0, 255), (255, 0, 0), (0, 0, 255), (0, 0, 0)]
    for i, col in enumerate(bars):
        box(i * S / 8, 0, (i + 1) * S / 8, band * 1.6, col)
    for i in range(11):
        v = round(i * 25.5)
        box(i * S / 11, band * 1.6, (i + 1) * S / 11, band * 2.5, (v, v, v))
    gy0, gy1 = round(band * 2.5), round(band * 3.2)
    for x in range(S):
        v = round(x * 255 / max(1, S - 1))
        di.line([(x, gy0), (x, gy1 - 1)], fill=(v, v, v))
    fy0, fy1 = band * 3.2, band * 4.2
    for gi, p in enumerate((8, 5, 3, 2, 1)):
        gx = round(S * 0.08 + gi * S * 0.17)
        gw = round(S * 0.15)
        box(gx, fy0, gx + gw, fy1, (0, 0, 0))
        for x in range(0, gw, p * 2):
            box(gx + x, fy0, gx + min(x + p, gw), fy1, (255, 255, 255))
    for i, col in enumerate([(204, 0, 0), (0, 170, 0), (0, 0, 204)]):
        box(i * S / 3, band * 4.2, (i + 1) * S / 3, band * 5, col)
    box(0, band * 5, S, S, (255, 255, 255))
    font = _get_font(max(10, round(R * 0.11)))
    tb = di.textbbox((0, 0), "EYEDIM", font=font)
    di.text((R - (tb[2] - tb[0]) / 2 - tb[0], band * 5.5 - (tb[3] - tb[1]) / 2 - tb[1]),
            "EYEDIM", fill=(0, 0, 0), font=font)

    mask = Image.new("L", (S, S), 0)
    ImageDraw.Draw(mask).ellipse([0, 0, S - 1, S - 1], fill=255)
    cx, cy = w // 2, h // 2
    img.paste(inner, (cx - R, cy - R), mask)
    d.ellipse([cx - R, cy - R, cx + R, cy + R], outline=(255, 255, 255),
              width=max(2, R // 80))
    d.line([(cx - R * 0.12, cy + R * 0.5), (cx + R * 0.12, cy + R * 0.5)],
           fill=(255, 255, 255), width=max(1, R // 150))
    return img

PANEL_TEST_PATTERNS = [lambda w, h: render_grid(w, h),
                       lambda w, h: render_grid(w, h, 4),
                       lambda w, h: render_grid(w, h, 8),
                       render_test_card]

def _monitor_rects():
    rects = []
    failures = []
    try:
        cursor = win32api.GetCursorPos()
    except Exception:
        cursor = None
    try:
        raw_monitors = win32api.EnumDisplayMonitors(None, None)
    except Exception as exc:
        raw_monitors = []
        _tray_debug(f"panel test enumeration failed: {exc!r}")
    for _h, _dc, rect in raw_monitors:
        try:
            l, t_, r, b = rect
            under = (cursor is not None
                     and l <= cursor[0] < r and t_ <= cursor[1] < b)
            rects.insert(0, rect) if under else rects.append(rect)
        except Exception as exc:
            failures.append(exc)
    if failures:
        _tray_debug(
            f"panel test: skipped {len(failures)} display(s): {failures[0]!r}")
    if not rects:
        rects = [(0, 0, root_window.winfo_screenwidth(), root_window.winfo_screenheight())]
    return rects

def show_panel_test(icon=None, item=None):
    ui_call(_toggle_panel_test)

def _toggle_panel_test():
    if panel_test_windows:
        close_panel_test()
    else:
        _open_panel_test()

def close_panel_test(restore_gamma=True):
    global panel_test_windows, _panel_test_hint_job
    wins = panel_test_windows
    if not wins:
        return
    panel_test_windows = []
    if _panel_test_hint_job is not None:
        try:
            root_window.after_cancel(_panel_test_hint_job)
        except Exception:
            pass
        _panel_test_hint_job = None
    for win in wins:
        try:
            win.destroy()
        except Exception:
            pass
    _set_dim_suppressed(False)
    if restore_gamma and not _shutting_down.is_set():
        restore_gamma_for_all_monitors()

def _open_panel_test():
    global panel_test_windows, _panel_test_hint_job
    close_popup()
    close_about()
    prev_suppressed = _dim_suppressed
    screens = []
    gamma_applied = False
    try:
        _set_dim_suppressed(True)

        user32 = _user32
        old_ctx = None
        try:
            user32.SetThreadDpiAwarenessContext.restype = ctypes.c_void_p
            user32.SetThreadDpiAwarenessContext.argtypes = [ctypes.c_void_p]
            old_ctx = user32.SetThreadDpiAwarenessContext(
                _DPI_AWARE_CONTEXT)
        except Exception:
            old_ctx = None
        try:
            for left, top, right, bottom in _monitor_rects():
                w, h = right - left, bottom - top
                win = tk.Toplevel(root_window, bg="black")
                win.overrideredirect(True)
                win.attributes("-topmost", True)
                win.geometry(f"{w}x{h}+{left}+{top}")
                canvas = tk.Canvas(win, width=w, height=h, bg="black",
                                   highlightthickness=0, cursor="none")
                canvas.pack(fill=tk.BOTH, expand=True)
                screens.append((win, canvas, w, h))
            root_window.update_idletasks()
        finally:
            if old_ctx:
                try:
                    user32.SetThreadDpiAwarenessContext(ctypes.c_void_p(old_ctx))
                except Exception:
                    pass

        if not screens:
            raise RuntimeError("no screens for panel test")
        panel_test_windows = [s[0] for s in screens]
        request_gamma_update(0, 50, instant=True, all_monitors=True)
        gamma_applied = True

        total = len(PANEL_TEST_SOLIDS) + len(PANEL_TEST_PATTERNS)
        state = {"i": 0}
        photos = {}

        def hide_hint():
            global _panel_test_hint_job
            _panel_test_hint_job = None
            for _win, canvas, _w, _h in screens:
                try:
                    if canvas.winfo_exists():
                        canvas.delete("hint")
                except Exception:
                    pass

        def draw(canvas, w, h, i):
            canvas.delete("all")
            if i < len(PANEL_TEST_SOLIDS):
                canvas.config(bg="#%02x%02x%02x" % PANEL_TEST_SOLIDS[i])
                return
            key = (i, w, h)
            if key not in photos:
                from PIL import ImageTk
                img = PANEL_TEST_PATTERNS[i - len(PANEL_TEST_SOLIDS)](w, h)
                photos[key] = ImageTk.PhotoImage(img, master=canvas)
            canvas.config(bg="black")
            canvas.create_image(0, 0, image=photos[key], anchor="nw")

        def draw_hint(canvas, w, h, text):
            font_px = max(11, h // 70)
            tid = canvas.create_text(w // 2, h - h // 16, text=text, fill="#eeeeee",
                                     font=("Segoe UI", -font_px), tags="hint")
            x0, y0, x1, y1 = canvas.bbox(tid)
            pad = font_px // 2
            bg = canvas.create_rectangle(x0 - pad * 2, y0 - pad, x1 + pad * 2, y1 + pad,
                                         fill="#202020", outline="#3a3a3a", tags="hint")
            canvas.tag_lower(bg, tid)

        def show():
            global _panel_test_hint_job
            i = state["i"]
            names = t("test_screens")
            text = t("test_hint").format(i + 1, total, names[i] if i < len(names) else "")
            for _win, canvas, w, h in screens:
                draw(canvas, w, h, i)
                draw_hint(canvas, w, h, text)
            if _panel_test_hint_job is not None:
                try:
                    root_window.after_cancel(_panel_test_hint_job)
                except Exception:
                    pass
            _panel_test_hint_job = root_window.after(PANEL_TEST_HINT_MS, hide_hint)

        def step(delta):
            if not panel_test_windows:
                return
            state["i"] = (state["i"] + delta) % total
            show()

        for win, _canvas, _w, _h in screens:
            win.bind("<Button-1>", lambda e: step(1))
            win.bind("<space>", lambda e: step(1))
            win.bind("<Right>", lambda e: step(1))
            win.bind("<Return>", lambda e: step(1))
            win.bind("<Button-3>", lambda e: step(-1))
            win.bind("<Left>", lambda e: step(-1))
            win.bind("<BackSpace>", lambda e: step(-1))
            win.bind("<Escape>", lambda e: close_panel_test())

        show()
        for win, _canvas, _w, _h in screens:
            win.lift()
        screens[0][0].focus_force()
    except Exception as exc:
        _tray_debug(f"panel test failed: {exc!r}")
        panel_test_windows = []
        if _panel_test_hint_job is not None:
            try:
                root_window.after_cancel(_panel_test_hint_job)
            except Exception:
                pass
            _panel_test_hint_job = None
        for win, _canvas, _w, _h in screens:
            try:
                win.destroy()
            except Exception:
                pass
        _set_dim_suppressed(prev_suppressed)
        if gamma_applied and not _shutting_down.is_set():
            restore_gamma_for_all_monitors(instant=True)

def quit_app(icon, item):
    global _exiting
    if not _quit_lock.acquire(blocking=False):
        return
    if icon is None:
        # Ctrl+Q and the fallback launcher call quit_app(None, None);
        # without the icon reference the pystray loop never returns.
        icon = tray_icon_ref
    _exiting = True
    _shutting_down.set()
    _stop_display_watcher()
    try:
        if icon is not None:
            icon.visible = False
    except Exception:
        pass
    if _reapply_timer:
        _reapply_timer.cancel()
    stop_wheel_control()
    brightness_dirty.set()
    brightness_thread.join(3.0)
    if brightness_thread.is_alive():
        _tray_debug("quit: brightness worker did not stop in time")

    request_gamma_update(0, 50, instant=True, all_monitors=True)
    apply_gamma_direct(0, 50)
    if not restore_original_brightness():
        _tray_debug("quit: brightness restore incomplete")
    apply_gamma_direct(0, 50)
    save_config(clean_exit=True)

    ui_done = threading.Event()

    def shutdown():
        try:
            close_panel_test(restore_gamma=False)
            close_popup()
            close_about()
            for w in list(_dim_windows.values()):
                try:
                    w.destroy()
                except Exception:
                    pass
            _dim_windows.clear()
            try:
                root_window.quit()
                root_window.destroy()
            except Exception:
                pass
        finally:
            ui_done.set()

    ui_call(shutdown)
    ui_done.wait(1.5)
    try:
        if icon is not None:
            icon.visible = False
            icon.stop()
    except Exception:
        pass

WHEEL_STEP = 5
WHEEL_DELTA = 120
WHEEL_POLL_MS = 150
WM_MOUSEMOVE = 0x0200
WM_MOUSEWHEEL = 0x020A
WM_TIMER = 0x0113
WM_QUIT = 0x0012
WM_APP_WHEEL_ARM = 0x8000 + 21
WM_APP_WHEEL_STEP = 0x8000 + 22
WH_MOUSE_LL = 14
HC_ACTION = 0

class _MSLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [("pt", wintypes.POINT), ("mouseData", wintypes.DWORD),
                ("flags", wintypes.DWORD), ("time", wintypes.DWORD),
                ("dwExtraInfo", ctypes.c_size_t)]

class _NOTIFYICONIDENTIFIER(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("hWnd", wintypes.HWND),
                ("uID", wintypes.UINT), ("guidItem", GUID)]

def _tray_icon_rect():
    """Return the tray icon rectangle (left, top, right, bottom), or None."""
    try:
        icon = tray_icon_ref
        if icon is None:
            return None
        hwnd = getattr(icon, "_hwnd", None)
        if not hwnd:
            return None
        shell32 = _shell32
        shell32.Shell_NotifyIconGetRect.argtypes = [
            ctypes.POINTER(_NOTIFYICONIDENTIFIER), ctypes.POINTER(wintypes.RECT)]
        shell32.Shell_NotifyIconGetRect.restype = ctypes.c_long
        for uid in (0, id(icon) & 0xFFFFFFFF):
            nid = _NOTIFYICONIDENTIFIER(
                cbSize=ctypes.sizeof(_NOTIFYICONIDENTIFIER),
                hWnd=wintypes.HWND(int(hwnd)), uID=uid)
            r = wintypes.RECT()
            if shell32.Shell_NotifyIconGetRect(
                    ctypes.byref(nid), ctypes.byref(r)) == 0:
                return (int(r.left), int(r.top), int(r.right), int(r.bottom))
    except Exception:
        pass
    return None

def _popup_screen_position(pw, ph):
    """Place the popup next to the tray icon, independent of taskbar edge."""
    icon = _tray_icon_rect()
    if icon:
        il, it, ir, ib = icon
        cx, cy = (il + ir) // 2, (it + ib) // 2
        area = _monitor_work_area_at(cx, cy) or _active_monitor_work_area()
        wl, wt, wr, wb = area
        left_taskbar = ir <= wl
        right_taskbar = il >= wr
        if left_taskbar or right_taskbar:
            # For a vertical taskbar anchor to the bottom corner, where the
            # clock/notification area lives, instead of above the tray icon.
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
        # Keep the popup in the taskbar corner, not under the tray icon's
        # horizontal position (the notification area may be far from the edge).
        gap_left = il - wl
        gap_right = wr - ir
        if gap_left < gap_right and gap_left < int(80 * _ui_scale()):
            x = wl + 8
        else:
            x = wr - pw - 8
        x = max(wl + 6, min(wr - pw - 6, x))
        y = max(wt + 6, min(wb - ph - 6, y))
        return int(x), int(y)
    wl, wt, wr, wb = _active_monitor_work_area()
    return (int(max(wl + 6, wr - pw - int(10 * _ui_scale()))),
            int(max(wt + 6, wb - ph - int(60 * _ui_scale()))))

_LowLevelMouseProc = ctypes.WINFUNCTYPE(wintypes.LPARAM, ctypes.c_int,
                                        wintypes.WPARAM, wintypes.LPARAM)
_wheel_tid = None
_wheel_armed = False
_wheel_timer_failed = False

def _wheel_apply(steps):
    if _shutting_down.is_set() or steps == 0:
        return
    cur = current_brightness
    if steps > 0:
        val = (cur // WHEEL_STEP + steps) * WHEEL_STEP
    else:
        val = (-(-cur // WHEEL_STEP) + steps) * WHEEL_STEP
    val = max(0, min(100, val))
    if val != cur:
        set_brightness(val)

def _wheel_thread_main(ready):
    global _wheel_tid, _wheel_armed, _wheel_timer_failed
    user32 = _user32
    user32.SetWindowsHookExW.restype = ctypes.c_void_p
    user32.SetWindowsHookExW.argtypes = [ctypes.c_int, _LowLevelMouseProc,
                                         wintypes.HINSTANCE, wintypes.DWORD]
    user32.CallNextHookEx.restype = wintypes.LPARAM
    user32.CallNextHookEx.argtypes = [ctypes.c_void_p, ctypes.c_int,
                                      wintypes.WPARAM, wintypes.LPARAM]
    user32.UnhookWindowsHookEx.argtypes = [ctypes.c_void_p]
    user32.PostThreadMessageW.argtypes = [wintypes.DWORD, wintypes.UINT,
                                          wintypes.WPARAM, wintypes.LPARAM]
    user32.SetTimer.restype = ctypes.c_size_t
    user32.SetTimer.argtypes = [wintypes.HWND, ctypes.c_size_t, wintypes.UINT, ctypes.c_void_p]
    user32.KillTimer.argtypes = [wintypes.HWND, ctypes.c_size_t]
    kernel32 = _kernel32
    kernel32.GetModuleHandleW.restype = wintypes.HMODULE
    shell32 = _shell32
    shell32.Shell_NotifyIconGetRect.argtypes = [ctypes.POINTER(_NOTIFYICONIDENTIFIER),
                                                ctypes.POINTER(wintypes.RECT)]
    try:
        user32.SetThreadDpiAwarenessContext.restype = ctypes.c_void_p
        user32.SetThreadDpiAwarenessContext.argtypes = [ctypes.c_void_p]
        user32.SetThreadDpiAwarenessContext(
            _DPI_AWARE_CONTEXT)
    except Exception:
        pass

    tid = kernel32.GetCurrentThreadId()
    msg = wintypes.MSG()
    user32.PeekMessageW(ctypes.byref(msg), None, 0, 0, 0)
    _wheel_tid = tid
    ready.set()

    hook = None
    timer = 0
    rect = wintypes.RECT()
    acc = 0

    def icon_rect():
        icon = tray_icon_ref
        hwnd = getattr(icon, "_hwnd", None)
        if not hwnd:
            return False
        for uid in (0, id(icon) & 0xFFFFFFFF):
            nid = _NOTIFYICONIDENTIFIER(cbSize=ctypes.sizeof(_NOTIFYICONIDENTIFIER),
                                        hWnd=hwnd, uID=uid)
            r = wintypes.RECT()
            if shell32.Shell_NotifyIconGetRect(ctypes.byref(nid), ctypes.byref(r)) == 0:
                rect.left, rect.top, rect.right, rect.bottom = r.left, r.top, r.right, r.bottom
                return True
        return False

    def inside(x, y):
        return rect.left <= x < rect.right and rect.top <= y < rect.bottom

    def on_wheel(l_param):
        nonlocal acc
        info = ctypes.cast(l_param, ctypes.POINTER(_MSLLHOOKSTRUCT)).contents
        if not inside(info.pt.x, info.pt.y):
            return False
        acc += ctypes.c_short((info.mouseData >> 16) & 0xFFFF).value
        steps = int(acc / WHEEL_DELTA)
        if steps:
            acc -= steps * WHEEL_DELTA
            user32.PostThreadMessageW(tid, WM_APP_WHEEL_STEP, steps & 0xFFFFFFFF, 0)
        return True

    def hook_proc(n_code, w_param, l_param):
        try:
            if n_code == HC_ACTION and w_param == WM_MOUSEWHEEL and on_wheel(l_param):
                return 1
        except Exception:
            pass
        return user32.CallNextHookEx(None, n_code, w_param, l_param)

    proc = _LowLevelMouseProc(hook_proc)

    def disarm():
        global _wheel_armed
        nonlocal hook, timer, acc
        if timer:
            user32.KillTimer(None, timer)
            timer = 0
        if hook:
            user32.UnhookWindowsHookEx(hook)
            hook = None
        acc = 0
        _wheel_armed = False

    def cursor_inside():
        pt = wintypes.POINT()
        return bool(user32.GetCursorPos(ctypes.byref(pt))) and inside(pt.x, pt.y)

    try:
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            if msg.message == WM_APP_WHEEL_ARM:
                if _shutting_down.is_set() or _wheel_timer_failed:
                    continue
                if not icon_rect():
                    pt = wintypes.POINT()
                    user32.GetCursorPos(ctypes.byref(pt))
                    rect.left, rect.top = pt.x - 16, pt.y - 16
                    rect.right, rect.bottom = pt.x + 16, pt.y + 16
                if hook is None:
                    hook = user32.SetWindowsHookExW(WH_MOUSE_LL, proc,
                                                    kernel32.GetModuleHandleW(None), 0)
                    if not hook:
                        _wheel_armed = False
                        continue
                if not timer:
                    timer = user32.SetTimer(None, 0, WHEEL_POLL_MS, None)
                    if not timer:
                        _tray_debug("wheel: SetTimer failed; disarming")
                        _wheel_timer_failed = True
                        disarm()
                        continue
                _wheel_armed = True
            elif msg.message == WM_TIMER:
                if hook is not None:
                    # Refresh the rect only when the shell can still locate
                    # the icon; otherwise keep the cursor-based fallback.
                    icon_rect()
                    if _shutting_down.is_set() or not cursor_inside():
                        disarm()
            elif msg.message == WM_APP_WHEEL_STEP:
                steps = ctypes.c_int(msg.wParam & 0xFFFFFFFF).value
                ui_call(_wheel_apply, steps)
            else:
                user32.TranslateMessage(ctypes.byref(msg))
                user32.DispatchMessageW(ctypes.byref(msg))
    finally:
        disarm()

def start_wheel_control(icon):
    ready = threading.Event()
    threading.Thread(target=_wheel_thread_main, args=(ready,), daemon=True).start()
    ready.wait(2.0)
    if not ready.is_set() or not _wheel_tid:
        _tray_debug("wheel: control thread did not become ready")
        return
    handlers = getattr(icon, "_message_handlers", None)
    on_notify = getattr(icon, "_on_notify", None)
    if not isinstance(handlers, dict) or on_notify is None:
        return
    for code, fn in list(handlers.items()):
        if fn == on_notify:
            def notify(wparam, lparam, _orig=fn):
                if lparam == WM_MOUSEMOVE and not _wheel_armed and _wheel_tid:
                    _user32.PostThreadMessageW(_wheel_tid, WM_APP_WHEEL_ARM, 0, 0)
                return _orig(wparam, lparam)
            handlers[code] = notify
            break

def stop_wheel_control():
    if _wheel_tid:
        try:
            _user32.PostThreadMessageW(_wheel_tid, WM_QUIT, 0, 0)
        except Exception:
            pass

_ensure_writable_temp()
_tray_debug(f"start argv={sys.argv!r}")

tray_icon_ref = pystray.Icon(
    "Eyedim",
    create_text_icon(current_brightness),
    f"Eyedim - Brightness: {current_brightness}%",
    pystray.Menu(
        pystray.MenuItem(lambda item: t("menu_settings"), show_popup, default=True),
        pystray.MenuItem(lambda item: t("menu_panel_test"), show_panel_test),
        pystray.MenuItem(lambda item: t("menu_about"), show_about),
        pystray.MenuItem(lambda item: t("menu_autostart"), toggle_autostart,
                         checked=lambda item: is_autostart_enabled()),
        pystray.MenuItem(lambda item: t("menu_lang"), toggle_language),
        pystray.MenuItem(lambda item: t("menu_theme_dark" if THEME == "light" else "menu_theme_light"), toggle_theme),
        pystray.MenuItem(lambda item: t("menu_reset_dim"), reset_dim_action),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem(lambda item: t("menu_exit"), quit_app)
    )
)

tray_icon_ref.default_action = show_popup
start_wheel_control(tray_icon_ref)
update_tray_icon()
enqueue_brightness(None, force=True)
request_gamma_static()
start_display_watcher()
save_config()
ui_call(_rebuild_dim_overlays)

if "--show" in sys.argv:
    def _show_startup_popup():
        try:
            if popup_window is None:
                _show_popup_ui()
        except Exception:
            pass
    try:
        root_window.after(1200, _show_startup_popup)
    except Exception:
        pass

def _log_tray_state():
    try:
        _tray_debug(f"visible={tray_icon_ref.visible} title={tray_icon_ref.title!r}")
    except Exception as e:
        _tray_debug(f"visible-check error {e!r}")

def _tray_fallback_check():
    if _tray_icon_added is not True and "--show" not in sys.argv:
        _tray_debug(f"tray add result={_tray_icon_added!r}; showing test launcher")
        _show_test_launcher()

try:
    root_window.after(3000, _log_tray_state)
    root_window.after(3200, _tray_fallback_check)
except Exception:
    pass

tray_icon_ref.run()
