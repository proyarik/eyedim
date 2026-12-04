# Eyedim refactor — итоговый отчёт (2026-12-04)

## Кратко

Завершены этапы **0–2f** (модель состояния, refresh, offline-мониторы) и
**сервисы 3a–3p**; этап 4 выполнен частично: entry point split, About,
tray-меню, panel test, слайдер, цвета/изображения, layout/scale/fonts,
color-picker helpers. Полный UI-split (popup и color picker как окна) и
остаток stage 5 остаются.

Состояние на чекпоинте: **320/320 unittest OK**, `py_compile` всех модулей,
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

`eyedim_app.py` остаётся composition root с popup/color picker UI,
display watcher и запуском Tk/трея.

## Ключевые гарантии

- Runtime values/dims/original/last/target/dim_all/show_contrast принадлежат
  `AppState`; `monitor_values` — live-view, offline исключён.
- Offline-мониторы сохраняют настройки в config и переживают restart/refresh.
- `save_config` сериализует state (`to_config`) с orphan-ключами.
- Brightness worker/VCP writer/gamma/restore/dim controller/tray menu/About
  вынесены без изменения поведения; каждый подэтап проверен reviewer’ом.
- 320 тестов: state/refresh/monitors/settings/gamma/brightness/winapi/dimming/
  UI-color/layout/slider/labels/fonts/about/images/scale/widgets/tray/entry/
  color-picker/dialog/popup/panel-pattern/panel-controller helpers.

## Что осталось (следующая сессия)

1. **Stage 3 остаток**: display watcher и остальные ctypes-обвязки из
   `eyedim.pyw` → `eyedim_winapi.py`; app-level тесты/harness.
2. **Stage 4**:
   - entry point, panel test, color picker, popup window/close/watch уже
     сделаны;
   - popup mini-map/key helpers, display watcher, финальная уборка.
3. **Stage 5**: убрать legacy-алиасы/обёртки, финальный README/CI/чек-лист;
   push/tag — по запросу.

## Проверки/артефакты

- Финальная проверка: **274/274 OK**, яркость 16/16, гамма нейтральна,
  процессов Eyedim нет, рабочее дерево чистое кроме untracked `test/`.
- `python -m unittest discover -s tests -p "test_*.py"` → 274 OK.
- `python -m py_compile` всех `eyedim_*.py` + `eyedim_ui/*.py` → OK.
- PyInstaller `--onedir` + exe smoke 2026-12-04 09:25.
- Документация: `docs/architecture/monitor-state-refactor.md`,
  `docs/architecture/REFACTOR-STATUS.md`.
- Git: рабочее дерево чистое, кроме untracked `test/`; push не делался.

## Почему компьютер не выключен

Objective требует полного завершения этапов 2a-ii–5 и только затем shutdown.
Stage 4 (UI/tray/entry) и остаток stage 3/5 не завершены, поэтому shutdown не
выполнялся; goal остаётся активным. При необходимости продолжить — начать с
`eyedim_ui/popup.py` и `eyedim_app.main()`.
