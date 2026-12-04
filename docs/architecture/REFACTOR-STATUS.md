# Статус рефакторинга Eyedim — чекпоинт 2026-12-04 02:47 MSK

Подробный итоговый отчёт: [REFACTOR-FINAL-REPORT.md](REFACTOR-FINAL-REPORT.md).

## Что сделано и закоммичено

| Коммит | Содержание |
|---|---|
| `7d6c835` | релиз v2.3.19: per-monitor gamma, 0% brightness, shutdown hardening |
| `81e57ac` | этап 0: `eyedim_monitors.py`, fakes/тесты enumerate |
| `88bcba1` | этап 1: `eyedim_refresh.py`, `plan_refresh`, revision-guard |
| `f6dbf9b` | этап 2: модель `AppState`/`MonitorState`, config parsing |
| `ab9a310` | 2a-i: startup-парсинг через `AppState.from_config` |
| `4d6c9ba` | 2a-ii-1: values/all_values — алиасы state; metadata refresh |
| `604459a` | 2a-ii-2: per-monitor dim через `DimMap` |
| `db9f3cc` | 2a-ii-3: `OriginalMap`/`LastAppliedMap`, orphan-ключи |
| `41a3c83` | 2a-ii-4: `dim_all`/`show_contrast` в state |
| `0d75636` | 2e: удалены `current_*`/`target`-глобалы |
| `1848036` | 2f: offline-мониторы сохраняются в state/config |
| `d11781a` | `save_config` через `AppState.to_config` |
| `bf7f8c6` | 3a: `eyedim_settings.py` |
| `2a2d8f1` | 3b: `eyedim_gamma.apply_gamma_pairs` |
| `511089d` | 2b: brightness worker читает state, `desired_values` удалён |
| `3fe66b2` | 2c: gamma snapshots из online state |
| `72ddee8` | 3c: `eyedim_brightness.spring_step`/`advance_brightness` |
| `660209e` | 3d: `eyedim_winapi.Win32GammaApi` |
| `01962ee` | 3e: `eyedim_dimming.DimController` |
| `7704a0c` | 3f (частично): `restore_brightness` в `eyedim_brightness` |
| `b6aa521` | 3f (частично): `VcpWriter` в `eyedim_brightness` |
| `7ff3fa2` | cleanup: `monitor_values` → `MonitorValuesMap` |
| `ffbc055` | 3f: `BrightnessWorker` в `eyedim_brightness` |
| `f7e8655` | 4a: `eyedim_ui/colors.py` |
| `b6ec788` | 4b: `eyedim_ui/layout.py` |
| `2509946` | 4c: `ThinSlider` в `eyedim_ui/widgets.py` |
| `9dcde50` | 4d: color history helpers |
| `e77221e` | 4e: target label helpers |
| `b048264` | 4f: popup placement geometry |
| `a394349` | 4g: UI font helper |
| `7540db3` | 4h: About geometry |
| `43d2836` | 4i: UI photo cache |
| `0131eb4` | 4j: rounded canvas helper |
| `d0ecb00` | 4k: UI scale helper |
| `4fc13a1` | 4l: tray menu module |
| `7a9d51f` | 4m: About dialog module |
| `20c38ec` | 4n: tinted icon rendering |
| `b57eb2a` | 3o: DXVA2 init to winapi |
| `679b6bb` | 3p: dim window Win32 helpers |
| `f84c1a6` | 4o: `eyedim_app.py` + thin `eyedim.pyw` |
| `c0ac1b3` | 4p: color-picker state/layout helpers |
| `ab4cfd5` | 4q: panel-test patterns |
| `b6c4ee8` | 4r: panel-test controller |
| `c4c1a8a` | 4s: color-picker state math |
| `ce9d4e1` | 4t: color-picker placement |
| `a571cbb` | 4u: hex input parsing |
| `0407caa` | 4v: canvas draw helpers |
| `af37c07` | 4w: panel monitor ordering |
| `17709cc` | 4x: eyedropper pixel read |
| `624b64a` | 4y: eyedropper poll state machine |
| `22715b6` | 4z: color picker dialog |
| `987e7d5` | 4aa: popup window module |
| `884da43` | 4ab: popup close lifecycle |
| `f3e8782` | 4ac: popup watch/mouse helpers |
| `c64633d` | 4ad: popup mini-map/key |

Проверки на момент чекпоинта:

- `python -m py_compile` всех модулей — OK.
- `python -m unittest discover -s tests -p "test_*.py"` — **325/325 OK**.
- `py_compile` всех модулей и `eyedim_ui/*.py` — OK.
- PyInstaller `--onedir` собран; exe стартует, трей виден (smoke 2026-12-04 03:18).
- PyInstaller `--onedir` собирается, все `eyedim_*` модули в архиве.
- Live smoke на двух iiyama: старт, popup/tray, set brightness/night/dim, target, refresh,
  offline-монитор, save; после quit яркость 16/16, гамма нейтральна.
- Агент-ревьюер проверял каждый подэтап; блокеры (stale metadata, orphan roundtrip,
  `DimMap` offline lookup, temp leak, worker stale `p`) исправлены и перепроверены.

## Где сейчас state

`AppState` — источник истины для values/all_values, per-monitor dim, original/last
(с orphan-ключами), target, `dim_all`, `show_contrast`, `online`-флагов.
`current_*`/`target`-глобалы удалены; UI/tray/popup используют `state.selection()`/
`state.target`. `monitor_values`/`DimMap(online_only=True)`/`MONITORS` — только online;
`save_config`/`to_config` пишут все мониторы, включая offline.

## Что осталось

1. **3 (остаток)**: перенести остальные ctypes/pywin32/DXVA2-обвязки из
   `eyedim_app.py` в `eyedim_winapi.py` (гамма-адаптер, DXVA2 init и dim
   helpers уже там).
2. **4. UI/tray/app**: popup window/close, color picker, panel test, entry
   уже сделаны; остались popup watch/mouse/mini-map helpers и финальная уборка.
3. **5. Уборка**: `monitor_values` уже live-view; остались legacy-обёртки/алиасы,
   если получится убрать; README/CI уже обновлены.

## Известные nits

- `DimMap.__delitem__` удаляет `MonitorState`; app не использует.
- `set_original_map`/`set_last_applied_map` не чистят live-поля при частичном mapping.
- `enqueue_brightness(value)` меняет persistent values (legacy-ветка не используется).
- `refresh_monitors` применяет outcome даже при `changed=False` для стабильного offline.
- App-level alias/worker/offline тесты — только live/harness, unit-тестов нет.
- `test/` (файл замечаний) остаётся untracked, в git не добавлялся.

## Состояние машины

- Запущенных Eyedim нет.
- Яркость 16/16; гамма нейтральна.
- Рабочее дерево git чистое, кроме untracked `test/`.
- Push не делался; тег `v2.3.19` указывает на `7d6c835`.
- Полный этап 4–5 не завершён, поэтому компьютер **не выключался**; goal остаётся
  активным для следующего раунда.

## Как продолжить

```powershell
cd D:\MYPROJECTS\Eyedim
python -m unittest discover -s tests -p "test_*.py" -v
# далее — popup/color picker/panel test, затем UI cleanup
```
