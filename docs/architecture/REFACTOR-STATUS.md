# Статус рефакторинга Eyedim — чекпоинт 2026-12-04 02:20 MSK

## Что сделано и закоммичено

| Коммит | Содержание |
|---|---|
| `7d6c835` | релиз v2.3.19: per-monitor gamma, 0% brightness, shutdown hardening |
| `81e57ac` | этап 0: `eyedim_monitors.py`, fakes/тесты enumerate |
| `88bcba1` | этап 1: `eyedim_refresh.py`, `plan_refresh`, revision-guard |
| `f6dbf9b` | этап 2: модель `AppState`/`MonitorState`, config parsing |
| `ab9a310` | 2a-i: startup-парсинг через `AppState.from_config` |
| `4d6c9ba` | 2a-ii-1: `monitor_values`/`all_values` — алиасы state; metadata refresh |
| `604459a` | 2a-ii-2: per-monitor dim через `DimMap` |
| `db9f3cc` | 2a-ii-3: `OriginalMap`/`LastAppliedMap`, orphan-ключи |
| `41a3c83` | 2a-ii-4: `dim_all`/`show_contrast` — только в state |

Проверки на момент чекпоинта:

- `python -m py_compile eyedim.pyw eyedim_core.py eyedim_monitors.py eyedim_refresh.py eyedim_state.py` — OK.
- `python -m unittest discover -s tests -p "test_*.py"` — **123/123 OK**.
- PyInstaller `--onedir` собирается, `eyedim_monitors`/`eyedim_refresh`/`eyedim_state`/`eyedim_core` в архиве.
- Live smoke на двух iiyama: старт, трей, dim/original/last пробы; после quit яркость 16/16, гамма нейтральна.
- Агент-ревьюер проверял каждый подэтап; блокеры F1 (fallback values, orphan roundtrip, stale metadata) исправлены и перепроверены.

## Где сейчас state

`AppState` — источник истины для:

- per-monitor values (`monitor_values` — алиасы списков);
- `all_values`;
- per-monitor dim (`DimMap`);
- `original_brightness`/`last_applied_brightness` (`OriginalMap`/`LastAppliedMap`, orphan-ключи);
- `dim_all`, `show_contrast`;
- target (синхронизируется; пока остаётся глобальным зеркалом).

`current_*`/`target`-глобал и UI-кэши ещё не удалены — это следующий подэтап 2e.

## Что осталось

1. **2e**: заменить `current_brightness/night_light/contrast/dim` и `target`-зеркало на
   `state.selection()`/`state.target`; popup/mini-map/tray читают state. После этого
   убрать `current_*` и глобальный `target`.
2. **2f**: offline-мониторы: `online=False` вместо удаления из `refresh`, сохранение
   values/dim/original для отключённых, возврат при переподключении; `target_values`
   только по online.
3. **3**: вынести `settings`, `gamma`, `brightness`, `dimming`, `winapi` в модули;
   добавить тесты планировщиков, hardware — ручной чек-лист.
4. **4**: вынести UI/popup/color picker/about/panel test, tray, `eyedim_app.main()`;
   `eyedim.pyw` — тонкий entry point.
5. **5**: убрать legacy-алиасы, обновить README, добавить CI (py_compile + unittest).

## Известные nits

- `DimMap.__delitem__` удаляет `MonitorState` — не используется; семантика несимметрична.
- `set_original_map`/`set_last_applied_map` не чистят live-поля при частичном mapping
  (app передаёт полный outcome — ок).
- `target` — глобальное зеркало до 2e.
- App-level alias/refresh тесты — только live-проба/harness, unit-тестов нет.
- `test/` (файл замечаний) остаётся untracked, в git не добавлялся.

## Состояние машины

- Запущенных Eyedim нет.
- Яркость 16/16; гамма нейтральна.
- Рабочее дерево git чистое, кроме untracked `test/`.
- Push не делался; тег `v2.3.19` указывает на `7d6c835`.

## Как продолжить

```powershell
cd D:\MYPROJECTS\Eyedim
python -m unittest discover -s tests -p "test_*.py"
# далее — 2e: current_*/target → state.selection()/state.target
```
