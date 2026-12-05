# Eyedim refactor — итоговый отчёт (2026-12-04)

## Кратко

Рефакторинг завершён: этапы **0–2f** (модель состояния, refresh,
offline-мониторы), **сервисы 3a–3q** (gamma/brightness/VCP/DXVA2/dim/tray/
watcher) и **UI 4a–4ad** (entry point, About, panel test, color picker,
popup, слайдеры, цвета/изображения, layout/scale/fonts).

`eyedim.pyw` — тонкий entry point; `import eyedim_app` не поднимает Tk/трей.
`eyedim_app.py` остаётся composition root: `main()`, Tk-поток, tray, quit,
тонкие обёртки; UI-окна и сервисы живут в отдельных модулях.

Состояние: **333/333 unittest OK**, `py_compile` всех модулей, PyInstaller
`--onedir` собирается, exe стартует и показывает трей; после проверок
яркость 16/16, гамма нейтральна, процессов Eyedim нет.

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
| `eyedim_winapi.py` | gamma adapter, DXVA2 init, dim-window/pixel helpers |
| `eyedim_dimming.py` | `DimController` |
| `eyedim_watcher.py` | display/power/session watcher |
| `eyedim_tray.py` | tray menu construction |
| `eyedim_app.py` | composition root, `main()`, quit, Tk thread |
| `eyedim_ui/` | colors, layout, slider, labels, fonts, about, images, scale, widgets, popup, color picker dialog, panel test |

## Ключевые гарантии

- Runtime values/dims/original/last/target/dim_all/show_contrast принадлежат
  `AppState`; `monitor_values` — live-view, offline исключён.
- Offline-мониторы сохраняют настройки в config и переживают restart/refresh.
- `save_config` сериализует state (`to_config`) с orphan-ключами.
- Brightness worker/VCP writer/gamma/restore/dim controller/tray menu/About/
  popup/color picker/panel test/watcher вынесены без изменения поведения;
  каждый подэтап проверен reviewer’ом.
- `quit_app` безопасен до старта и при `brightness_thread=None`; watcher
  останавливается и снимает регистрации.
- 333 теста: state/refresh/monitors/settings/gamma/brightness/winapi/dimming/
  watcher/UI-color/layout/slider/labels/fonts/about/images/scale/widgets/tray/
  entry/color-picker/dialog/popup/panel helpers.

## Проверки/артефакты

- `python -m unittest discover -s tests -p "test_*.py"` → **333 OK**.
- `python -m py_compile` всех `eyedim_*.py` + `eyedim_ui/*.py` → OK.
- PyInstaller `--onedir` + exe smoke 2026-12-04 10:40; live popup/color/panel/
  About probes; brightness 16/16, gamma neutral, no Eyedim processes.
- Release `release-v2.3.19/eyedim.exe` + zip пересобраны (SHA256
  `1994D51FAD256A091B7950AB3C2D8B70F7ECBCC65A4047B619D03DAC921CA94B`),
  exe smoke 10:42.
- Документация: `docs/architecture/monitor-state-refactor.md`,
  `docs/architecture/REFACTOR-STATUS.md`.
- Git: `main` and tag `v2.3.19` pushed; GitHub release
  https://github.com/proyarik/eyedim/releases/tag/v2.3.19 published;
  рабочее дерево чистое, кроме untracked `test/`.

## Финальная уборка

- Удалены мёртвые watcher-глобалы, старые UI-функции и неиспользуемые
  color-picker параметры; importer/CI/run-tests обновлены.
- `monitor_values`/`DimMap` оставлены как live-view compatibility-слой:
  UI читает их, offline-значения при этом не протекают.
- Shutdown выполняется после финального коммита и проверок по требованию
  objective.
