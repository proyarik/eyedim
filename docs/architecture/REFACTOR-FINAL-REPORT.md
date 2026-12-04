# Eyedim refactor — итоговый отчёт (2026-12-04)

## Кратко

Завершены этапы **0–2f** (модель состояния, refresh, offline-мониторы) и
**большая часть этапа 3** (сервисы/железо); этап 4 (UI/tray/entry point)
выполнен частично: вынесены About, tray-меню, слайдер, цвета/изображения,
layout/scale/fonts. Полный UI-split (popup, color picker, panel test,
`eyedim_app.main()`) и остаток stage 5 остаются.

Состояние на чекпоинте: **274/274 unittest OK**, `py_compile` всех модулей,
PyInstaller `--onedir` собирается, exe стартует и показывает трей; после
проверок яркость 16/16, гамма нейтральна, процессов Eyedim нет.
`eyedim.pyw` — тонкий entry point, `import eyedim_app` не поднимает Tk/трей.

## Что вынесено

| Модуль | Содержимое |
|---|---|
| `eyedim_core.py` | чистые gamma/brightness/ramp helpers |
| `eyedim_monitors.py` | Win32 enumerate, SBC mapping, snapshot |
| `eyedim_refresh.py` | `plan_refresh` (added/removed/offline/returned) |
| `eyedim_state.py` | `AppState`/`MonitorState`, `DimMap`, `MonitorValuesMap`, `OriginalMap`/`LastAppliedMap`, `Selection` |
| `eyedim_settings.py` | config path/load/atomic write |
| `eyedim_gamma.py` | gamma ramp apply + `GammaApi` |
| `eyedim_brightness.py` | spring, `VcpWriter`, `BrightnessWorker`, restore |
| `eyedim_winapi.py` | gamma adapter, DXVA2 init, dim-window helpers |
| `eyedim_dimming.py` | `DimController` |
| `eyedim_tray.py` | tray menu construction |
| `eyedim_app.py` | composition root, `main()`, watcher/quit |
| `eyedim_ui/` | colors, layout, slider, labels, fonts, about geometry/dialog, images, scale, widgets |

`eyedim.pyw` остаётся крупным app-модулем с popup/color picker/panel test,
запуском Tk/трея и глобальными Tk-виджетами.

## Ключевые гарантии

- Runtime values/dims/original/last/target/dim_all/show_contrast принадлежат
  `AppState`; `monitor_values` — live-view, offline исключён.
- Offline-мониторы сохраняют настройки в config и переживают restart/refresh.
- `save_config` сериализует state (`to_config`) с orphan-ключами.
- Brightness worker/VCP writer/gamma/restore/dim controller/tray menu/About
  вынесены без изменения поведения; каждый подэтап проверен reviewer’ом.
- 274 теста: state/refresh/monitors/settings/gamma/brightness/winapi/dimming/
  UI-color/layout/slider/labels/fonts/about/images/scale/widgets/tray/entry/
  color-picker/panel-pattern helpers.

## Что осталось (следующая сессия)

1. **Stage 3 остаток**: display watcher и остальные ctypes-обвязки из
   `eyedim.pyw` → `eyedim_winapi.py`; app-level тесты/harness.
2. **Stage 4**:
   - entry point split уже сделан (`eyedim_app.py` + тонкий `eyedim.pyw`);
   - popup UI → `eyedim_ui/popup.py`;
   - color picker → `eyedim_ui/color_picker.py`;
   - panel test → `eyedim_ui/panel_test.py`.
3. **Stage 5**: убрать legacy-алиасы/обёртки, финальный README/CI/чек-лист;
   push/tag — по запросу.

## Проверки/артефакты

- Финальная проверка: **274/274 OK**, яркость 16/16, гамма нейтральна,
  процессов Eyedim нет, рабочее дерево чистое кроме untracked `test/`.
- `python -m unittest discover -s tests -p "test_*.py"` → 274 OK.
- `python -m py_compile` всех `eyedim_*.py` + `eyedim_ui/*.py` → OK.
- PyInstaller `--onedir` + exe smoke 2026-12-04 09:19.
- Документация: `docs/architecture/monitor-state-refactor.md`,
  `docs/architecture/REFACTOR-STATUS.md`.
- Git: рабочее дерево чистое, кроме untracked `test/`; push не делался.

## Почему компьютер не выключен

Objective требует полного завершения этапов 2a-ii–5 и только затем shutdown.
Stage 4 (UI/tray/entry) и остаток stage 3/5 не завершены, поэтому shutdown не
выполнялся; goal остаётся активным. При необходимости продолжить — начать с
`eyedim_ui/popup.py` и `eyedim_app.main()`.
