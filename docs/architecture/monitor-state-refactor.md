# Переход к `MonitorState`, модульная архитектура и тесты `enumerate/refresh`

Статус: **этапы 0–2f и сервисы 3a–3p реализованы; UI 4a–4o частично** (2026-12-04): добавлены
`eyedim_monitors.py`, `eyedim_refresh.py`, `eyedim_state.py`,
`eyedim_settings.py`, `eyedim_gamma.py`, `eyedim_brightness.py`,
`eyedim_winapi.py`, `eyedim_dimming.py`, `eyedim_app.py`; startup/runtime state
принадлежит `AppState`, `current_*`/`target`-глобалы удалены, UI читает
`state.selection()`/`state.target`; отключённые мониторы сохраняются как
`online=False`. `eyedim.pyw` — тонкий entry point; импорт `eyedim_app` не
поднимает Tk/трей. Display watcher и popup/color picker/panel test пока в
`eyedim_app.py`. Добавлены `tests/fakes.py`, `tests/test_monitors.py`,
`tests/test_refresh.py`, `tests/test_state.py`, `tests/test_settings.py`,
`tests/test_gamma.py`, `tests/test_brightness.py`, `tests/test_winapi.py`,
`tests/test_dimming.py`, `tests/test_ui_colors.py`,
`tests/test_ui_labels.py`, `tests/test_ui_fonts.py`,
`tests/test_ui_images.py`, `tests/test_app_entry.py`,
`tests/test_ui_panel_test.py`, `tests/test_ui_color_picker.py`;
всего 333 теста. Этап 4 (popup/color picker/panel test) и остаток 3/5 — план.
Основание: замечания 3.1–3.2 из `test/Eyedim_замечания_chatgpt_2.txt` и текущая практика
поддержки `eyedim.pyw` (5 200 строк, один файл; на момент начала было 27 unit-тестов
только для чистых функций).

## 1. Цель и принципы

Цель — убрать дублирующиеся источники состояния и сделать обнаружение/обновление мониторов
тестируемым без Windows-дисплеев, не меняя поведение UI и формат `config.json`.

Принципы:

1. **Один источник истины** для мониторов и настроек — `AppState`, а не 15 глобальных переменных.
2. **Снимки вместо гонок**: рабочие потоки и UI получают неизменяемый `AppStateSnapshot`,
   а не читают mutable-словари.
3. **Железо и ОС — за интерфейсами**: Win32, `screen_brightness_control` и GDI инжектируются,
   поэтому тесты не трогают реальные мониторы.
4. **Пошагово, с сохранением поведения**: каждый этап — отдельный коммит, который можно
   откатить и проверить на двух мониторах.
5. **`eyedim.pyw` нельзя импортировать в тестах** (при импорте стартуют Tk, трей, потоки),
   поэтому тестируемый код выносится в side-effect-free модули.

## 2. Текущее состояние

### 2.1. Глобальное состояние

| Переменная | Смысл | Кто пишет | Кто читает |
|---|---|---|---|
| `MONITORS`, `MONITOR_BY_KEY` | список/индекс живых мониторов | startup, `refresh_monitors` | почти весь UI и воркеры |
| `monitor_values: {key: [brightness, night, contrast]}` | настройки по мониторам | `set_*`, `toggle_preset`, `_set_target`, `refresh_monitors` | gamma, brightness, dim, tray, popup |
| `dim_values: {key: int}` | затемнение по мониторам | `set_dim`, `_reset_dim`, preset | overlays, tray |
| `all_values` | значения режима «все мониторы» | `_write_target_value`, preset | `target_values`, save |
| `dim_all` | затемнение режима «все» | `_write_target_dim`, preset | `target_dim`, save |
| `target` | `"all"` или ключ монитора | `_set_target`, refresh | UI, set_*, save |
| `current_brightness/night_light/contrast/dim` | кэш выбранной цели | set_*, preset, refresh, `_set_target` | 70+ мест UI, трей, слайдеры |
| `original_brightness` | яркость до запуска Eyedim | startup, refresh | `restore_original_brightness`, save |
| `last_applied_brightness` | что последним записали в монитор | brightness worker | startup-эвристика, save |
| `desired_values` | цель для spring-анимации яркости | `sync_desired_values`, `enqueue_brightness` | brightness worker |
| `preset_snapshot`, `preset_active` | снимок для кнопки «Default» | `toggle_preset`, `_set_target`, `_commit_user_mode` | то же |
| `show_contrast` | показывать ли слайдер контраста | popup | gamma, UI, save |

Проблемы, которые это создаёт:

- `monitor_values[key]` мутируется на месте, а воркеры делают свои копии (`dict`, `tuple`)
  в разных местах; легко забыть про lock или сделать неполный снимок.
- `current_*` — производные значения, но хранятся отдельно и обновляются вручную;
  после `refresh`/preset/target их легко рассинхронизировать.
- `desired_values` дублирует `monitor_values[key][0]`.
- `refresh_monitors` удаляет записи отсутствующих мониторов: временный сбой перечисления
  или отключение экрана теряет их настройки при следующем `save_config`.
- `preset_active` дублирует `preset_snapshot is not None`.
- Часть кода читает глобалы без `_monitor_lock` (UI), часть — под ним (воркеры).

### 2.2. Потоки

| Поток | Что делает | Что читает |
|---|---|---|
| Tk-поток | окна, слайдеры, `_set_target`, preset, dim, panel test | `current_*`, `MONITORS`, `dim_values` |
| `gamma_worker` | плавная гамма по `_gamma_states` | снимок `monitor_values` |
| `brightness_worker` | spring-анимация, DDC/WMI, VCP | снимок `desired_values` + `MONITOR_BY_KEY` |
| VCP-writer (на монитор) | `SetVCPFeature` | значение, `_display_io_lock` |
| `_save_worker` | отложенная запись конфига | снимок состояния |
| display watcher | WM_DISPLAYCHANGE / power / unlock | `_monitors_dirty`, `schedule_reapply` |
| reapply timer | `refresh_monitors` + brightness + gamma | всё состояние |
| tray (pystray) | меню, quit | `current_*`, `target` |
| wheel hook | яркость по колесу | `current_brightness` |

### 2.3. Блокировки

| Lock | Защищает | Текущее правило |
|---|---|---|
| `_monitor_lock` (RLock) | monitor_values, dim_values, target, original/last_applied | берут UI и воркеры, но не везде |
| `_display_io_lock` | все DDC/CI-вызовы `sbc`/DXVA2 | не держать вместе с `_monitor_lock` |
| `gamma_lock` | `_gamma_states`, `_gamma` | только gamma |
| `_config_lock` | запись `config.json` | только save |

Новое правило (зафиксировать в коде и тестах): **никогда не удерживать `state_lock` во время
вызова железа**; сначала снимок под lock, затем release, затем `_display_io_lock`.
Иерархия: `state_lock` → снимок → `display_io_lock`. Обратный порядок запрещён.

## 3. Целевая модель данных

### 3.1. `MonitorState`

Переходная форма (минимум изменений в существующем коде): значения остаются списком,
как сейчас, но переезжают в объект.

```python
@dataclass
class MonitorState:
    key: str
    iface: str
    device: str
    name: str
    rect: tuple[int, int, int, int]
    hmon: int | None
    primary: bool
    sbc_index: int | None = None
    sbc_method: str | None = None
    values: list[int] = field(default_factory=lambda: list(DEFAULT_PRESET))
    dim: int = 0
    original_brightness: int | None = None
    last_applied_brightness: int | None = None
    online: bool = True
    order: int = 0

    def selection(self) -> tuple[int, int, int]:
        return (self.values[0], self.values[1], self.values[2])
```

Целевая форма (после миграции потребителей): поля `brightness`, `night_light`, `contrast`
вместо `values`, чтобы не было «магических индексов 0/1/2». Оба шага описаны в этапах.

Решение: **сначала переходная форма**. Она позволяет механически заменить
`monitor_values[key]` → `state.monitors[key].values` и `dim_values[key]` → `.dim`,
не переписывая одновременно все 70+ чтений UI.

### 3.2. `AppState`

```python
@dataclass
class AppState:
    monitors: dict[str, MonitorState]
    order: list[str]                       # порядок UI: primary, затем top/left
    target: str = "all"                    # "all" | key
    all_values: list[int] = field(default_factory=lambda: list(DEFAULT_PRESET))
    dim_all: int = 0
    preset: PresetSnapshot | None = None
    show_contrast: bool = False

    # производные, без хранения current_*
    def live_monitors(self) -> list[MonitorState]: ...
    def live_keys(self) -> set[str]: ...
    def selection(self) -> Selection: ...
    def target_values(self) -> tuple[int, int, int]: ...
    def target_dim(self) -> int: ...
    def values_are_mixed(self, pos: int) -> bool: ...
    def dim_is_mixed(self) -> bool: ...
```

Инварианты:

1. `target == "all"` или `target` есть в `monitors` и `monitors[target].online`.
2. `order` содержит каждый online-ключ ровно один раз, в порядке UI.
3. `all_values` — ровно 3 значения 0–100.
4. `preset.monitors` — подмножество известных ключей; `preset` либо есть, либо `None`.
5. Offline-мониторы хранят настройки, но не участвуют в `selection`, `target_values`,
   `values_are_mixed`, overlays, gamma и brightness.
6. Для `target == "all"` selection — поэлементный максимум по online-мониторам
   (сохраняем текущую семантику «≈ максимум»).

```python
@dataclass(frozen=True)
class Selection:
    brightness: int
    night_light: int
    contrast: int
    dim: int
```

`current_*` заменяются на `state.selection()`. UI после каждой команды получает свежий
`Selection` и обновляет слайдеры/трей; никаких отдельных глобальных кэшей.

### 3.3. Пресет

```python
@dataclass(frozen=True)
class PresetSnapshot:
    all_values: tuple[int, int, int]
    monitors: Mapping[str, tuple[int, int, int]]
    dim_all: int
    dims: Mapping[str, int]
```

`preset_active` становится свойством `state.preset is not None`. Семантика
`toggle_preset`/`_commit_user_mode`/`_set_target` сохраняется 1:1: снимок делается только
для выбранных ключей (`target` или все), при ручном изменении снимок восстанавливается
для невыбранных ключей, а `all_values`/`dim_all` — как сейчас. Это нужно закрепить
тестами до переноса.

### 3.4. Offline-мониторы (рекомендация)

Добавить `online: bool` и **не удалять** настройки при исчезновении монитора:

- `refresh` помечает пропавшие `online=False`, сохраняет `values`/`dim`/`original`.
- `save_config` пишет offline-записи в те же `monitors`/`dim_monitors` (старые версии
  их просто не увидят, потому что строят состояние только по живым мониторам).
- при возврате монитора значения восстанавливаются, `sbc_index` переназначается.
- новый монитор наследует `all_values` и (рекомендация) `dim_all`, а не 0.

Это устраняет потерю настроек при временном сбое/отключении. Альтернатива — оставить
текущее удаление, но тогда нужен отдельный «карантин» на N секунд; сложнее и менее полезно.

## 4. Целевые модули

Пока остаёмся на плоских файлах `eyedim_*.py`, чтобы не ломать `run-dev*.cmd`,
PyInstaller-команду и путь `eyedim.pyw`. Пакет `eyedim/` — возможный следующий шаг.

| Модуль | Ответственность | Зависит от |
|---|---|---|
| `eyedim_core.py` | чистые функции: clamp, gamma ramp, интерполяция, dim alpha, plan restore | stdlib |
| `eyedim_winapi.py` | загрузка DLL, прототипы, `GetSystemMetrics`, `SetDeviceGammaRamp`, DDC-хелперы | ctypes, pywin32 |
| `eyedim_monitors.py` | `RawMonitor`, `EnumerationResult`, `MonitorEnumeration`, `map_sbc_indices`, `enumerate`, `monitor_dicts` | core, winapi, `BrightnessApi` |
| `eyedim_refresh.py` | `plan_refresh`: снимок текущего состояния + enumeration → outcome | core, monitors |
| `eyedim_state.py` | `MonitorState`, `AppState`, `Selection`, `PresetSnapshot`, инварианты, `to/from_config` | core |
| `eyedim_settings.py` | чтение/запись `config.json`, debounce, миграции | state |
| `eyedim_gamma.py` | gamma worker, fade, применение ramp | state snapshot, winapi |
| `eyedim_brightness.py` | очередь/spring, VCP-writers, restore | state snapshot, `BrightnessApi` |
| `eyedim_dimming.py` | overlay-окна (Tk) | state snapshot, UI |
| `eyedim_panel_test.py` | окна теста матрицы | gamma, dimming, UI |
| `eyedim_ui/` (позже) | popup, слайдеры, color picker, about, mini-map | state/selection, commands |
| `eyedim_tray.py` | иконка, меню, wheel | state/selection, commands |
| `eyedim_app.py` | composition root, watcher, quit, `main()` | все сервисы |
| `eyedim.pyw` | 3 строки: `from eyedim_app import main; main()` | app |

Направление зависимостей: `entry → app → services → state/core/winapi`.
Сервисы не импортируют UI. UI не лезет в железо, а вызывает команды app/сервисов.
`BrightnessApi`/`MonitorApi` — `Protocol`-интерфейсы, реализации `SbcBrightnessApi` и
`Win32MonitorApi`; тесты подставляют фейки.

## 5. Конфиг

Формат `config.json` **не меняется**. Опционально добавить `"schema_version": 2` —
старые версии его проигнорируют. Ключи остаются прежними:

- `mode` (`user`/`default`) — производное от `preset is not None`;
- `target`, `all`, `user` (legacy-дубль), `monitors`, `dim_all`, `dim_monitors`,
  `original_brightness`, `last_applied_brightness`, UI-поля.

Правила парсинга:

1. Значения clamp 0–100. Для `all`/`user` битые записи → `DEFAULT_PRESET`;
   для `monitors[key].values`: отсутствующие/короткие → `all_values`,
   битый компонент length-3 → соответствующий `DEFAULT_PRESET`-компонент.
2. `target` вне известных ключей → `"all"`.
3. `original_brightness`: 0 допустим; `None` — «неизвестно».
4. `monitors`/`dim_monitors` содержат и offline-записи (после этапа 2); при старте
   состояние строится по результату enumeration, offline-записи сохраняются в state.
5. `save_config` пишет снимок под `state_lock`; файл — атомарно через `.tmp` + `os.replace`.

## 6. Команды и снимки

Вместо прямых мутаций глобалов — команды `AppState` (или `AppController`):

- `set_value(pos, val)` — запись в target/all, сброс preset по текущей семантике.
- `set_dim(val)`.
- `set_target(key)` — валидация, восстановление preset (как `_set_target`).
- `toggle_preset()`.
- `commit_user_mode()`.
- `refresh(enumeration, read_brightness)` — добавляет/помечает/удаляет мониторы,
  пересчитывает selection, возвращает `RefreshOutcome` (added/removed/reloaded/target_reset).
- `to_config()/from_config()`.

После команды app:

1. берёт `snapshot = state.snapshot()`;
2. обновляет UI через `ui_call` (selection, mini-map, tray);
3. `enqueue_brightness(snapshot.brightness_targets)`;
4. `request_gamma(snapshot.gamma_pairs)`;
5. `apply_dim(snapshot.dims)`;
6. `schedule_save()`.

Воркеры получают только снимок: `gamma_worker` — `dict[key, (nl, contrast)]`,
`brightness_worker` — `dict[key, brightness]`, VCP — коэффициенты. Это устраняет
необходимость `desired_values` и повторных `dict(monitor_values)`.

## 7. Этапы перехода

### Этап 0. Вынести `enumerate` и маппинг SBC + тесты (низкий риск)

Файлы:

- новый `eyedim_monitors.py`;
- новый `tests/test_monitors.py`;
- `eyedim.pyw`: удалить `enumerate_monitors`, `_assign_sbc_indices`, `_sbc_index`,
  `_monitor_key`, `_monitor_interface_id`, `_monitor_friendly_name`; импортировать
  обёртки из `eyedim_monitors`.

Интерфейсы:

```python
@dataclass(frozen=True)
class RawMonitor:
    handle: int | None
    rect: Rect
    device: str
    iface: str
    name: str
    primary: bool

@dataclass(frozen=True)
class EnumerationResult:
    monitors: tuple[RawMonitor, ...]
    failures: tuple[str, ...] = ()
    used_fallback: bool = False

@dataclass(frozen=True)
class SbcMatch:
    key: str
    index: int | None
    method: str | None
    name: str | None
    warning: str | None = None

class MonitorApi(Protocol):
    def enum_display_monitors(self) -> list[tuple[int, Rect]]: ...
    def monitor_info(self, handle: int) -> Mapping: ...
    def interface_id(self, device: str) -> str: ...
    def friendly_name(self, device: str) -> str: ...
    def screen_size(self) -> tuple[int, int]: ...

class BrightnessApi(Protocol):
    def list_monitors_info(self) -> list[Mapping]: ...
    def get_brightness(self, index: int) -> list[int] | None: ...
    def set_brightness(self, value: int, index: int) -> None: ...

def enumerate_monitors(api: MonitorApi | None = None,
                       logger: Callable[[str], None] | None = None) -> EnumerationResult: ...

def map_sbc_indices(monitors: Sequence[RawMonitor],
                    infos: Sequence[Mapping],
                    logger: Callable[[str], None] | None = None
                    ) -> list[SbcMatch]: ...
```

`map_sbc_indices` возвращает список, выровненный по `monitors` (одинаковый порядок и длина),
чтобы не терять мониторы с одинаковым `iface`. `enumerate_monitor_dicts()` — совместимая
обёртка, отдающая прежние словари для `eyedim.pyw`.

Поведение этапа 0 — как в `7d6c835`, с одним намеренным отличием:
- primary первым, затем top/left, затем индекс;
- `key = sha1(iface)[:10]`;
- fallback `Display`/`primary`, если ничего не нашли;
- маппинг по serial/UID, затем по name/model, затем одиночный fallback;
- ambiguous/duplicate → `None`; non-dict элементы `infos` сохраняют свои исходные
  позиции (не сдвигают SBC-индексы);
- ошибки одного монитора не скрывают остальные; ошибки пишутся через `logger`;
- **намеренное отличие:** при двух мониторах с одинаковым ключом оба получают
  `sbc_index=None` (warning), чтобы не управлять не тем дисплеем. Это реализует
  рекомендацию 9.4; раньше индексы оставались и приложение схлопывало ключ молча.

`eyedim.pyw` продолжает работать со словарями: `enumerate_monitor_dicts()`
закрывает 3 call-site (startup, restore, refresh). На нормальных данных поведение
идентично `7d6c835`; отличия только защитные и явно перечисленные:
generator-падение ловится, не-строковые `Device`/`iface` приводят к пропуску
дисплея, несовпадение длин monitor/match — `ValueError`, дубликаты ключей
отключают SBC (см. выше).

Тесты — 30+ кейсов (раздел 8). Для `refresh` на этом этапе тестируется только
`enumerate`/`map_sbc_indices`; сам `refresh_monitors` пока не трогаем.

Критерии: на нормальных данных приложение ведёт себя как раньше, тесты не трогают
железо, `python -m unittest` зелёный.

### Этап 1. Чистый планировщик `refresh` + тесты — реализован

Файлы: `eyedim_refresh.py`, `tests/test_refresh.py`;
в `eyedim_monitors.py` добавлен `enumerate_monitor_snapshot()` (полный результат
enumeration + matches + dicts) и свойство `EnumerationResult.complete`.

```python
@dataclass(frozen=True)
class MonitorView:
    key: str
    values: tuple[int, int, int]
    dim: int
    original: int | None

@dataclass(frozen=True)
class RefreshInput:
    monitors: Mapping[str, MonitorView]
    target: str
    all_values: tuple[int, int, int]
    originals: Mapping[str, int | None] | None = None  # сохраняет offline-записи

@dataclass(frozen=True)
class RefreshedMonitor:
    key: str
    values: tuple[int, int, int]
    dim: int
    original: int | None

@dataclass(frozen=True)
class RefreshOutcome:
    monitors: dict[str, RefreshedMonitor]
    originals: dict[str, int | None]  # включает записи исчезнувших мониторов
    target: str
    added: tuple[str, ...]
    removed: tuple[str, ...]
    reloaded: tuple[str, ...]
    warnings: tuple[str, ...]
    changed: bool

def plan_refresh(state: RefreshInput,
                 new_monitors: Sequence[Mapping[str, Any]],
                 read_brightness: Callable[[int], int | None],
                 complete: bool = True) -> RefreshOutcome: ...
```

`plan_refresh` чистый, кроме инжектированного `read_brightness`; блокировка
`_display_io_lock` — ответственность обёртки в `eyedim.pyw`, а не планировщика.
Метаданные (name/rect/primary) для применения берутся из `enumerate_monitor_snapshot()`.

Правила (реализованы):

1. При неполном enumeration (`failures` или `used_fallback`) и уже известных мониторах —
   **не делать деструктивный refresh**: вернуть `changed=False`/warnings, состояние сохранить.
   `refresh_monitors` дополнительно выходит до применения.
2. Новый монитор: `values = all_values`, `dim = 0` (как сейчас; переход на `dim_all` —
   отдельное решение и тест в этапе 2), `original` читается через
   `read_brightness(sbc_index)` только если индекс есть.
3. `original` 0 — валиден; значения вне 0–100 → `None`.
4. Пропавший монитор: в этапе 1 удаляется (как сейчас), `target` → `all`, если он был выбран;
   `originals` для него сохраняется.
5. Порядок и `added/removed` детерминированы; повторный вызов идемпотентен.
6. `read_brightness` вызывается только для новых/нулевых original; ошибки → `None` + warning.

`refresh_monitors` переписан в тонкую обёртку: снимок `RefreshInput`, `plan_refresh`,
применение outcome, обновление `current_*`, `desired_values`, UI и workers.
Дополнительно введён `_state_revision`: снимок фиксирует ревизию, а применение outcome
проверяет её под `_monitor_lock`. Если пользователь изменил яркость/dim/target, пока
читалась яркость, outcome не применяется; refresh повторяется позже. Тесты: 24 сценария;
всего в проекте 86 тестов.

Критерии: hotplug/повторный refresh работает как раньше; при сбое enumeration настройки
не теряются; тесты покрывают 10+ сценариев.

### Этап 2. Ввести `eyedim_state.py` и `AppState` (высокий риск, но по частям)

Порядок подэтапов, каждый — отдельный коммит:

1. **2a. Startup/config**: `AppState.from_config(raw, enumeration)`; заменить
   `MONITORS`/`MONITOR_BY_KEY`/`monitor_values`/`dim_values`/`target`/`all_values`/`dim_all`
   на `state`. Пока оставить совместимые локальные ссылки на чтение, чтобы UI не менялся.
2. **2b. Brightness**: `desired_values` удалить; worker получает
   `snapshot.brightness_targets`; `last_applied` пишется в `MonitorState`.
3. **2c. Gamma**: `gamma_worker` получает `snapshot.gamma_pairs`; `request_gamma_*`
   читает state, а не глобалы.
4. **2d. Dim + preset**: `target_dim`, `_write_target_dim`, `toggle_preset`,
   `_commit_user_mode`, `_set_target` переводятся на методы `AppState`.
5. **2e. UI**: `current_*` заменяются на `Selection`; popup/mini-map/tray читают
   `state.selection()`/`state.order`.
6. **2f. Offline-мониторы**: добавить `online`, не удалять настройки, обновить save/load.

После 2a–2f прямых обращений к старым глобалам не остаётся; `MonitorState` можно
разложить на поля `brightness/night_light/contrast` (отдельный механический коммит).

### Этап 3. Вынести сервисы

- `eyedim_settings.py`: load/save/sanitize/debounce; `settings` не знает про Tk.
- `eyedim_gamma.py`: worker, fade, `apply_gamma_values`, DDC-restore-триггер.
- `eyedim_brightness.py`: spring, VCP, retries, restore.
- `eyedim_dimming.py`: overlays.
- `eyedim_winapi.py`: всё ctypes/pywin32, без Tk.

### Этап 4. UI, tray, точка входа

- `eyedim_ui/` (popup, sliders, color picker, about, mini-map, panel test).
- `eyedim_tray.py`.
- `eyedim_app.py` с `main()`; `eyedim.pyw` — тонкий entry point.
- После этого импорт `eyedim_app` не запускает приложение; появляется возможность
  интеграционных тестов без трея.

### Этап 5. Уборка

- Удалить legacy-обёртки и неиспользуемые глобалы.
- Обновить README (структура, тесты).
- Добавить в CI (или локальный скрипт) `py_compile` + `unittest`.
- Проверить PyInstaller-сборку с новыми модулями.

## 8. Тесты `enumerate/refresh`

Все тесты — stdlib `unittest`, без Tk, трея, `eyedim.pyw` и реальных мониторов.
Фейки — в `tests/fakes.py`.

```python
class FakeMonitorApi:
    def __init__(self, raw=None, info=None, info_errors=None,
                 iface=None, names=None, screen=(1920, 1080)): ...
    def enum_display_monitors(self): ...
    def monitor_info(self, handle): ...   # может бросить по info_errors
    def interface_id(self, device): ...
    def friendly_name(self, device): ...
    def screen_size(self): ...

class FakeBrightnessApi:
    def __init__(self, infos=None, reads=None, get_error=None): ...
    def list_monitors_info(self): ...
    def get_brightness(self, index): ...   # пишет вызовы в self.calls
    def set_brightness(self, value, index): ...
```

### 8.1. `tests/test_monitors.py`

| ID | Сценарий | Ожидание |
|---|---|---|
| E1 | два монитора, primary вторым в enumeration | primary первый, индексы 0/1, ключи sha1, rect/name сохранены |
| E2 | `GetMonitorInfo` падает для одного | второй остаётся, `failures` содержит ошибку, fallback не включается |
| E3 | падают все | fallback `Display`/`primary`, `used_fallback=True` |
| E4 | `EnumDisplayMonitors` падает | fallback + failure, без исключения |
| E5 | `EnumDisplayDevices` падает | `iface == device`, ключ стабилен |
| E6 | пустое friendly name | fallback `DeviceString` → device |
| E7 | маппинг по serial | `sbc_index`/`sbc_method` из info |
| E8 | маппинг по UID | то же |
| E9 | маппинг по name/model | то же |
| E10 | два кандидата на один монитор | `sbc_index=None`, warning |
| E11 | duplicate index на два монитора | второй `None` |
| E12 | один монитор + один info без serial | fallback index 0 |
| E13 | `list_monitors_info` падает/пуст | все `None`, без исключения |
| E14 | `sbc_index` = -1/строка | `None` |
| E15 | одинаковые iface | warning; оба монитора получают `sbc_index=None`, чтобы не управлять не тем дисплеем |

### 8.2. `tests/test_refresh.py`

| ID | Сценарий | Ожидание |
|---|---|---|
| R1 | те же мониторы, original заполнен | значений/оригиналов не меняет, `get_brightness` не вызывается |
| R2 | новый монитор с индексом | наследует `all_values`, `dim=0` (этап 1), читает original |
| R3 | новый монитор, original=0 | 0 сохраняется (не `None`) |
| R4 | original=101/None/ошибка чтения | `None`, warning, без падения |
| R5 | нет sbc_index у нового | чтения нет, original `None` |
| R6 | enumeration с failures | деструктивный refresh не выполняется, состояние сохраняется |
| R7 | `used_fallback` | как R6 |
| R8 | монитор пропал (полный enumeration) | запись удаляется, target → all, added/removed корректны |
| R9 | выбранный монитор пропал | `target_after == "all"` |
| R10 | повторный refresh | идемпотентен, порядок стабилен |
| R11 | два новых монитора | читаются оба, значения не смешиваются |
| R12 | `read_brightness` не вызывается параллельно с записью яркости | покрыто live-smoke и ревью обёртки `read_brightness`/`_display_io_lock`; отдельного unit-теста нет, т.к. это app-level код |
| R13 | last_applied/оригиналы не сбрасываются у существующих | сохраняются |
| R14 | config roundtrip (этап 2) | values/dim/original/offline переживают save/load |
| R15 | target=all и offline-монитор (этап 2) | offline не участвует в максимуме |

Дополнительно (этап 2): `tests/test_state.py` — пресеты, `_commit_user_mode`,
`values_are_mixed`, `selection`, offline, `to_config/from_config`.

### 8.3. Что не тестируется автоматически

- Реальный DDC/CI и VCP: только ручной чек-лист (два iiyama, hotplug, сон).
- Tk-окна: ручной smoke; после этапа 4 можно добавить интеграционный тест с фейковым Tk.
- Поведение драйвера при зависании: только бюджеты/логи, не unit-тест.

## 9. Открытые решения (нужно подтвердить)

1. **Offline-мониторы**: рекомендую сохранять настройки (этап 2f). Альтернатива —
   удалять как сейчас, но тогда временный сбой enumeration теряет настройки.
2. **Dim нового монитора**: рекомендую `dim_all` (как `all_values`), сейчас 0.
   Это заметное изменение поведения; если 0 — осознанное решение, зафиксировать тестом.
3. **Неполный enumeration**: рекомендую не делать деструктивный refresh (этап 1).
4. **Дубликаты ключей**: два монитора с одинаковым iface. Реализовано в этапе 0:
   warning + `sbc_index=None` для обоих (без переименования ключа). Переименование
   ключа сломало бы сохранённые настройки.
5. **Семантика `all`**: максимум для отображения и «записать всем» при движении слайдера —
   не меняем.
6. **Пресеты**: сохраняем текущую непростую семантику `_commit_user_mode`/`_set_target`;
   сначала тесты, потом перенос.
7. **Пакет vs плоские модули**: начинаем с плоских `eyedim_*.py`; пакет — после этапа 4.

## 10. Оценка и критерии готовности

Ориентировочно (один разработчик, с тестами и ручной проверкой):

| Этап | Оценка | Риск |
|---|---|---|
| 0. Модуль enumerate + тесты | 0.5–1 день | низкий (готово) |
| 1. Планировщик refresh + тесты | 1 день | средний (готово) |
| 2. AppState (2a–2f) | 3–4 дня | высокий |
| 3. Сервисы gamma/brightness/dim/settings | 2–3 дня | средний |
| 4. UI/tray/entry point | 2 дня | средний |
| 5. Уборка/CI | 0.5 дня | низкий |

Definition of done для каждого этапа:

- `python -m unittest discover -s tests` зелёный;
- `python -m py_compile eyedim.pyw eyedim_core.py <новые модули>`;
- поведение на двух мониторах не изменилось (кроме явно согласованных решений);
- один коммит на этап, понятное сообщение;
- `config.json` читается старой версией (обратная совместимость).

## 11. Вне рамок

- Полный редизайн UI и попапа.
- Смена формата `config.json` без обратной совместимости.
- Кроссплатформенность.
- Плагины/расширения.
- Автоматизация реального DDC/CI в CI.

## 12. Первый PR (этап 0) — чек-лист

1. Создать `eyedim_monitors.py` с `RawMonitor`, `EnumerationResult`, `SbcMatch`,
   `MonitorApi`, `Win32MonitorApi`, `BrightnessApi`, `SbcBrightnessApi`,
   `enumerate_monitors`, `map_sbc_indices`, `sbc_index`, `monitor_dicts`,
   `enumerate_monitor_dicts`.
2. Перенести из `eyedim.pyw` функции без изменения логики; `_tray_debug` передавать
   как `logger=`.
3. Обновить 3 call-site: startup, `restore_original_brightness`, `refresh_monitors`.
4. Добавить `tests/fakes.py` и `tests/test_monitors.py` (E1–E15).
5. Запустить:
   ```powershell
   python -m py_compile eyedim.pyw eyedim_core.py eyedim_monitors.py
   python -m unittest discover -s tests -p "test_*.py" -v
   ```
6. Ручной smoke: два монитора, старт, hotplug, Esc из теста матрицы, выход.
7. Убедиться, что `eyedim_core.py`/`eyedim_monitors.py` попадают в PyInstaller-сборку.

## 13. Второй PR (этап 1) — чек-лист (реализован)

1. `eyedim_refresh.py`: `MonitorView`, `RefreshInput`, `RefreshedMonitor`,
   `RefreshOutcome`, `plan_refresh`.
2. `eyedim_monitors.py`: `EnumerationResult.complete`, `MonitorEnumeration`,
   `enumerate_monitor_snapshot`.
3. `eyedim.pyw`: `refresh_monitors` собирает `RefreshInput`, вызывает `plan_refresh`,
   применяет outcome; при неполном enumeration и наличии текущих мониторов — выход
   без изменений.
4. `tests/test_refresh.py`: 24 сценария (no-op, add/remove, target reset,
   original 0/None/101, read exception, missing/bad index, incomplete enumeration,
   idempotency, duplicates).
5. Проверки:
   ```powershell
   python -m py_compile eyedim.pyw eyedim_core.py eyedim_monitors.py eyedim_refresh.py
   python -m unittest discover -s tests -p "test_*.py" -v
   ```
   Всего на момент этапа 1 — 86 тестов (с этапами 2a-ii/2e/2f/3/4a–4ad + watcher — 333).
6. Live-проба: копия приложения с таймером `refresh_monitors()` на двух мониторах —
   refresh завершился без исключений, `original_brightness` перечитан (16/16),
   приложение корректно вышло.
7. Live-проба гонки F1: во время `get_brightness` вызывается `set_brightness(77)`;
   refresh обнаружил смену `_state_revision`, не применил старый outcome, значения 77
   сохранились, в логе `state changed while reading monitors; retrying later`.

## 14. Этап 2: `AppState` (2a-i реализован, runtime ещё на глобалах)

`eyedim_state.py`:

- `MonitorState` (переходная форма с `values: list[int]`, metadata, `online`, `order`);
- `AppState` (`monitors`, `order`, `target`, `all_values`, `dim_all`, `preset`,
  `show_contrast`);
- `Selection`, `PresetSnapshot`;
- `bootstrap_original_brightness` / `bootstrap_last_applied` — точная копия
  startup-эвристики;
- `AppState.from_config(raw, monitors, current_brightness, first_run)` — парсинг
  текущего `config.json`, включая legacy-список `original_brightness`,
  `all`→`user`→default, clamp, target fallback, дубликаты ключей;
- `AppState.to_config(preferences, clean_exit)` — та же схема JSON;
- `selection`, `target_values`, `target_dim`, `values_are_mixed`, `dim_is_mixed`,
  `preset_active` (offline-мониторы исключены из выбора).

2a-i: `eyedim.pyw` на startup вызывает `AppState.from_config`, проецирует результат
в существующие глобалы и удаляет временные `_startup_state`/`_raw_now`.
2a-ii-1: `monitor_values` и `all_values` — **алиасы** списков `AppState`
(`state.monitors[key].values`, `state.all_values`), поэтому существующие чтения
работают без изменений. Все переприсваивания `monitor_values[key] = ...` заменены
на in-place `[:]`; `refresh_monitors` пересобирает `state.monitors/order` и алиасы.
`state.dim_all` и `state.show_contrast` теперь единственный источник; `dim_values` —
`DimMap`, `original_brightness`/`last_applied_brightness` — `OriginalMap`/`LastAppliedMap`
с поддержкой orphan-ключей. 2e: `current_brightness/night_light/contrast/dim` и
`target`-глобалы удалены; UI/трей/слайдеры читают `state.selection()` и `state.target`. `save_config` сериализует состояние через
`AppState.to_config` (включая orphans и `preset_active`), UI-настройки передаются
отдельным preferences-словарём. 2f: отключённые мониторы остаются в
`state.monitors` с `online=False`; `monitor_values`/`DimMap(online_only=True)`
содержат только подключённые; `plan_refresh` возвращает `offline`/`returned`,
values/dim/original/last сохраняются и переживают save/restart. Runtime-мутации
всех полей идут через state. 3a: `eyedim_settings.py` содержит `default_config_dir`,
`config_path`, `load_config`, `atomic_write_json`; app использует их вместо
локального JSON I/O. 3b: `eyedim_gamma.apply_gamma_pairs` принимает `GammaApi`
и применяет ramp’ы; Win32-адаптер остаётся в app, hardware-логика тестируется
фейком. 2b: `desired_values` удалён; brightness worker строит snapshot из
`state.monitors` (только online), `last_applied` пишется в `MonitorState`.
2c: gamma request/worker/apply_direct снимают online `state.monitors` под lock.
3c: `eyedim_brightness.spring_step` — чистая математика spring-анимации,
worker использует её вместо inline-формул. 3d: `eyedim_winapi.Win32GammaApi`
с инъекцией `win32gui`/`gdi32`; CreateDC fallback и ramp-вызов тестируются фейком.
3e: `eyedim_dimming.DimController` владеет окнами оверлеев; Tk-фабрика,
click-through и root-hwnd инжектируются. 3f (частично): `restore_brightness`
и `VcpWriter` вынесены в `eyedim_brightness` с инъекцией write/lock/dxva2;
`BrightnessWorker` содержит spring/retry/VCP loop; app передаёт callbacks.
`monitor_values` — `MonitorValuesMap`, read-only live-вьюха над state
(алиасы-словари больше не пересобираются). 4a: `eyedim_ui/colors.py` содержит
hex/rgb/hsv-конверсии и spectrum-изображения без Tk; app использует их.
4b: `eyedim_ui/layout.py` — позиция монитора, mini-map boxes и hit-testing.
4c: `eyedim_ui/widgets.ThinSlider` + чистая `eyedim_ui/slider.py`; app
фабрика передаёт scale/theme/thumb. 4d: `sanitize_history`/`push_history`
в `eyedim_ui/colors.py`. 4e: `eyedim_ui/labels.py` — target name/subtitle.
4f: `eyedim_ui/layout.popup_position` — tray/taskbar placement.
4g: `eyedim_ui/fonts.ui_font` — PIL font selection/fallback.
4h: `eyedim_ui/about.py` — about size/center/initial geometry.
4i: `eyedim_ui/images.PhotoCache` — PIL rendering/cache/transient eviction.
4j: `eyedim_ui/widgets.round_rect` — canvas rounded polygon.
4k: `eyedim_ui/scale.ui_scale` — DPI scale with root injection.
4l: `eyedim_tray.build_tray_icon` — menu structure with injected pystray.
4m: `eyedim_ui/about_dialog.AboutDialog` — about UI moved out of app.
4n: `eyedim_ui/images.tinted_icon` — tinted RGBA asset rendering.
3o: `eyedim_winapi.init_dxva2`/`PHYSICAL_MONITOR`/`VCP_BRIGHTNESS` moved.
3p: `dim_root_hwnd`/`make_click_through` moved to `eyedim_winapi`.
4o: `eyedim_app.py` + thin `eyedim.pyw` (`main()`), import is UI-side-effect free.
4p: `eyedim_ui/color_picker.py` — initial HSV state and layout helpers.
4q: `eyedim_ui/panel_patterns.py` — panel-test solids/grid/card renderers.
4r: `eyedim_ui/panel_test.PanelTestController` — panel window lifecycle.
4s: `color_picker` state math (`state_hex`, hsv/spectrum/lum apply).
4t: `color_picker.picker_position` — placement near popup/work area.
4u: `colors.extract_hex_code` — hex input parsing.
4v: `widgets.draw_round_rect`/`draw_vector_eyedropper` — canvas buttons/icons.
4w: `layout.order_panel_rects` — cursor monitor first.
4x: `winapi.sample_cursor_rgb` — eyedropper pixel read.
4y: `color_picker.eyedropper_action` — poll state machine.
4z: `ColorPickerDialog` — color picker window/state lifecycle.
4aa: `popup.show_popup_ui` — popup window construction.
4ab: `popup.close_popup` — popup close lifecycle.
4ac: popup autoclose/watch/mouse helpers.
4ad: popup mini-map and key handling.
3q: `eyedim_watcher.py` — display/power/session watcher.

Проверка: 20 000 случайных конфигов/мониторов/current brightness (включая
невалидные компоненты `values`) — проекция `AppState` совпала со старой
реализацией по all/monitors/target/dims/original/last/show_contrast.
Защитное отличие: `monitors`-записи без `Mapping`/`key` пропускаются, в живом
приложении такие записи недостижимы. `tests/test_state.py` — 40 тестов,
`tests/test_refresh.py` — 27, `tests/test_settings.py` — 10,
`tests/test_gamma.py` — 6, `tests/test_brightness.py` — 7, `tests/test_winapi.py` — 5, `tests/test_dimming.py` — 6,
`tests/test_brightness.py` — 20, `tests/test_ui_colors.py` — 8,
`tests/test_ui_layout.py` — 7, `tests/test_ui_slider.py` — 8, `tests/test_ui_labels.py` — 6,
`tests/test_ui_layout.py` — 13, `tests/test_ui_fonts.py` — 4,
`tests/test_ui_about.py` — 7, `tests/test_ui_images.py` — 5, `tests/test_ui_widgets.py` — 3, `tests/test_tray.py` — 3, `tests/test_ui_images.py` — 8, `tests/test_winapi.py` — 13, `tests/test_app_entry.py` — 2, `tests/test_ui_color_picker.py` — 5, `tests/test_ui_panel_patterns.py` — 5, `tests/test_ui_color_picker.py` — 15, `tests/test_ui_panel_test.py` — 4,
`tests/test_ui_widgets.py` — 7, `tests/test_ui_layout.py` — 16,
`tests/test_ui_color_picker.py` — 22, `tests/test_winapi.py` — 18,
`tests/test_ui_color_picker_dialog.py` — 5, `tests/test_ui_popup.py` — 11,
`tests/test_watcher.py` — 8. Всего 333 теста.
