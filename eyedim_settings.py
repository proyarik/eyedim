"""Small, testable config-file helpers (phase 3).

No Tk, no Win32, no monitor state: the app supplies the path and logger.
"""

from __future__ import annotations

import json
import os
import threading
import time
from typing import Any, Callable, Mapping


def default_config_dir(appdata: str | None = None) -> str:
    base = appdata or os.environ.get("APPDATA") or os.path.expanduser("~")
    return os.path.join(base, "Eyedim")


def config_path(config_dir: str) -> str:
    return os.path.join(config_dir, "config.json")


def load_config(path: str, logger: Callable[[str], None] | None = None
                ) -> dict[str, Any] | None:
    """Load a JSON object; missing/corrupt files return None."""
    try:
        with open(path, "r", encoding="utf-8-sig") as f:
            data = json.load(f)
    except FileNotFoundError:
        return None
    except Exception as exc:
        if logger is not None:
            logger(f"load_config failed: {exc!r}")
        return None
    if not isinstance(data, dict):
        if logger is not None:
            logger("load_config: root JSON value is not an object")
        return None
    return data


def atomic_write_json(path: str, data: Mapping[str, Any],
                      logger: Callable[[str], None] | None = None,
                      retries: int = 2) -> bool:
    """Write JSON via a temp file + replace, retrying transient errors."""
    last_error: Exception | None = None
    tmp = f"{path}.{os.getpid()}.{threading.get_ident()}.tmp"
    for attempt in range(max(1, retries)):
        try:
            os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(dict(data), f, indent=2)
            os.replace(tmp, path)
            return True
        except Exception as exc:
            last_error = exc
            try:
                os.unlink(tmp)
            except OSError:
                pass
            if attempt + 1 < max(1, retries):
                time.sleep(0.1)
    if logger is not None:
        logger(f"save_config failed: {last_error!r}")
    return False
