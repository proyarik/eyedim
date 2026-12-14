# Eyedim

Small Windows utility to control display **brightness**, **night light**, **contrast**, **dimming**, and **accent color** from the system tray.

![Screenshot](screenshot.webp)

## Features

- Brightness control across monitors (DDC/CI + WMI, with smooth transitions and tray mouse-wheel control at 5% per notch)
- Input source switching straight from the popup: each monitor icon shows its active port (VGA/HDMI/DisplayPort) and clicking the badge opens a port picker; the switch is sent over DDC/CI (VCP 0x60), confirmed by reading the value back, and automatically reverted to the previous port if the monitor does not confirm the new one within 5 seconds
- Night light (warm color temperature) and contrast adjustment via gamma ramp
- Software dimming layer down to near-black on any monitor, including panels where DDC/CI or gamma ramps are unavailable; `Ctrl+Alt+D` or the tray menu resets it instantly
- Per-monitor targeting: all adjustments apply to every display by default; click a display on the popup mini-map to adjust only that one (the choice is remembered), click the linked-monitors icon on the right to go back to "all monitors". If the displays differ, "all monitors" shows the maximum value marked with `≈`, and moving a slider applies that value to every display
- Accent color picker for sliders and the tray icon (Excel-style spectrum, luminance wheel control, HEX input/copy/paste, screen eyedropper, and recent colors history saved in `%APPDATA%\Eyedim\config.json`)
- "User" and "Default" preset modes
- Light and graphite dark themes, switched from the tray menu and remembered between launches; 3+ displays are arranged in a compact two-row grid in the popup selector
- Display panel & dead pixel test from the tray menu across all monitors at once (solid black, white, red, green, blue, and gray screens, three grid densities, and a test card; temporarily uses neutral gamma for accurate inspection; click/`Space`/`→` next, right-click/`←` back, `Esc` exit)
- Autostart with Windows
- English / Russian interface

## Requirements

- Windows 10 / 11
- Python 3.13+ (tested). Earlier versions may work but are not officially supported.

## Download

[![Download eyedim.exe](https://img.shields.io/badge/Download-eyedim.exe-brightgreen?style=for-the-badge&logo=windows)](https://github.com/proyarik/eyedim/releases/latest)

Latest version: **v2.4.1** (standalone `.exe` is around ~20 MB because it bundles the Python runtime and required libraries).

## Installation

Install dependencies:

```bash
pip install -r requirements.txt
```

## Usage

```bash
python eyedim.pyw
```

(or `pythonw eyedim.pyw` to run without a console window)

The app starts in the system tray. Left-click the tray icon to open the settings popup, or hover over it and scroll the mouse wheel to adjust brightness.

> **Input source switching** uses DDC/CI (VCP 0x60), so it must be enabled in
> the monitor's own menu. Each monitor icon in the popup shows its active port
> — click the badge (or right-click the icon) to pick another input. If the
> monitor does not confirm the new input within 5 seconds (the link dropped or
> it ignored the command), Eyedim writes the previous port back and reports it.
> A monitor that keeps its link and DDC alive on an inactive input (iiyama
> PL2492H does) still reports the switch even when that input has no signal, so
> a dark-but-confirmed switch cannot be detected automatically: switch back
> with the same badge. Port codes are vendor-specific (iiyama uses 0x04 for
> HDMI instead of the standard 0x11), so unknown models fall back to the
> standard codes and show unrecognised ones as `0xNN`.

> The app modules next to `eyedim.pyw` (`eyedim_app.py`, `eyedim_core.py`,
> `eyedim_monitors.py`, `eyedim_ddc.py`, `eyedim_refresh.py`,
> `eyedim_state.py`, `eyedim_settings.py`, `eyedim_gamma.py`,
> `eyedim_brightness.py`, `eyedim_winapi.py`, `eyedim_watcher.py`,
> `eyedim_dimming.py`, `eyedim_tray.py`, `eyedim_ui/`)
> must remain in the same folder when running from source. `eyedim.pyw` is a
> thin entry point that calls `eyedim_app.main()`; importing `eyedim_app` does
> not start Tk or the tray. PyInstaller bundles the modules automatically.

## Architecture

The runtime state lives in `AppState`/`MonitorState` (`eyedim_state.py`):
monitor values, dim, original/last-applied brightness, target, `dim_all` and
`show_contrast`. Online monitors are the only ones applied to hardware; offline
monitors keep their settings in `config.json`.

Pure modules:

- `eyedim_monitors.py` — Win32 enumeration + SBC index mapping;
- `eyedim_ddc.py` — DDC/CI input-source switching (VCP 0x60): port tables, one-shot write with read-back verification;
- `eyedim_refresh.py` — `plan_refresh` for added/removed/offline monitors;
- `eyedim_settings.py` — config paths, load and atomic JSON write;
- `eyedim_gamma.py` — gamma ramp application with injectable `GammaApi`;
- `eyedim_brightness.py` — spring math for brightness animation;
- `eyedim_winapi.py` — Win32 gamma adapter;
- `eyedim_watcher.py` — display/power/session watcher;
- `eyedim_ui/colors.py` — color conversions and spectrum images;
- `eyedim_ui/layout.py` — monitor position and mini-map layout;
- `eyedim_ui/popup.py` — popup window, close/watch, mini-map, keys;
- `eyedim_ui/color_picker_dialog.py` — color picker window;
- `eyedim_ui/panel_test.py` — panel test controller;
- `eyedim_tray.py` — tray menu construction.

See `docs/architecture/monitor-state-refactor.md` for the design,
`docs/architecture/REFACTOR-STATUS.md` for the completed checkpoint, and
`docs/architecture/REFACTOR-FINAL-REPORT.md` for the detailed final report.

## Running tests

```bash
python -m unittest discover -s tests -p "test_*.py" -v
```

The suite currently has 384 tests (pure state/refresh/enumerate/settings/
gamma/brightness/winapi/dimming/ddc/watcher/UI/tray helpers plus entry-point smoke tests and fakes). On Windows you can also run
`tests\run-tests.ps1`; CI runs the same commands on `windows-latest`.

## Building a standalone .exe

```bash
pip install pyinstaller
py -3.13 -m PyInstaller --noconsole --onefile --icon "icon.ico" --add-data "assets;assets" --add-data "icon.ico;." --upx-dir=. --upx-exclude=vcruntime140.dll eyedim.pyw
```

> The `assets/` folder, `icon.ico` and all `eyedim_*.py` modules must remain next to `eyedim.pyw` when running from source; the build flags bundle the assets and icon into the `.exe`, and PyInstaller picks up the modules automatically. `eyedim.pyw` remains the entry point.

> **Note:** The build was tested with **Python 3.13** and **[UPX 5.2.1](https://github.com/upx/upx/releases/tag/v5.2.1)**.
>
> UPX is used to compress the resulting `.exe` (around ~19.5 MB with bundled dependencies). It is **not** bundled with the project — download it separately:
>
> 1. Go to the [UPX releases page](https://github.com/upx/upx/releases).
> 2. Download `upx-5.2.1-win64.zip`.
> 3. Extract `upx.exe` into the project folder (the same directory as `eyedim.pyw`).
> 4. Run the build command above.
>
> If you don't want to use UPX at all, simply remove `--upx-dir=.` and `--upx-exclude=vcruntime140.dll`. The build will still succeed, producing a larger `.exe`.

## ⚠️ Note on antivirus

The pre-built `.exe` was compressed with UPX. Some antivirus software may falsely flag it as suspicious. If this happens, either:

- add `eyedim.exe` to your antivirus exclusions, or
- build from source using the instructions above.

The source code is fully open and available in this repository.

## License

Distributed under the terms of the **GNU General Public License v3.0**.
See the [LICENSE](LICENSE) file for details.