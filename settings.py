"""Настройки приложения.

Файлы конфигурации хранятся рядом с программой (портативный режим) либо в
%APPDATA%\\ScreenShoter, если папка программы недоступна для записи.
"""

import json
import os
import tempfile

import logger as L
import paths

CONFIG_PATH = paths.config_path()
TOOL_WIDTHS_PATH = paths.tool_widths_path()

DEFAULTS = {
    # Пустая строка означает «папка по умолчанию»; фактическое значение
    # подставляется в default_save_dir() при загрузке.
    "save_dir": "",
    "filename_template": "ScreenShoter_%Y-%m-%d_%H-%M-%S",
    "format": "png",
    "jpeg_quality": 100,
    "copy_to_clipboard": True,
    "auto_save": True,
    "theme": "dark",
    "hotkey_printscreen": True,
    "hotkey_region": True,
    "region_hotkey_pref": "Ctrl+Shift+A",
    "minimize_to_tray": True,
    "start_in_tray": True,
}

TOOL_WIDTHS_DEFAULTS = {
    "pen": 4,
    "line": 4,
    "arrow": 4,
    "rect": 4,
    "ellipse": 4,
    "eraser": 12,
    "blur": 24,
}

# Старые версии могли сохранить путь, которого нет на этом компьютере.
# Такие значения заменяются путём по умолчанию.


def default_save_dir():
    """Папка сохранения снимков по умолчанию для текущего пользователя."""
    return paths.default_save_dir()


def _is_foreign_user_path(path):
    """True, если путь ведёт в профиль другого пользователя Windows."""
    drive, tail = os.path.splitdrive(path)
    parts = [p for p in tail.replace("/", "\\").split("\\") if p]
    if len(parts) < 2 or parts[0].lower() != "users":
        return False
    current = (os.environ.get("USERNAME") or "").strip().lower()
    if not current:
        return False
    owner = parts[1].lower()
    # Служебные профили вроде "Public" и "Default" не принадлежат пользователю.
    if owner in ("public", "default", "default user", "all users"):
        return True
    return owner != current


def _drive_exists(path):
    drive, _ = os.path.splitdrive(path)
    if not drive:
        return True
    root = drive + os.sep
    try:
        return os.path.exists(root)
    except OSError:
        return False


def normalize_path(value, fallback=None):
    """Приводит путь из конфигурации к абсолютному и проверяет его.

    Раскрывает %ПЕРЕМЕННЫЕ% и ~, убирает кавычки. Если путь пустой,
    относится к профилю другого пользователя или на несуществующий диск,
    возвращается fallback (по умолчанию — папка сохранения по умолчанию).
    """
    if fallback is None:
        fallback = default_save_dir()

    if not isinstance(value, str):
        return fallback

    text = value.strip().strip('"').strip("'")
    if not text:
        return fallback

    try:
        expanded = os.path.expandvars(os.path.expanduser(text))
    except Exception:
        return fallback

    # Не удалось раскрыть переменную окружения — путь заведомо нерабочий.
    if "%" in expanded or "$" in expanded:
        return fallback

    if not os.path.isabs(expanded):
        expanded = os.path.join(os.path.expanduser("~"), expanded)

    normalized = os.path.normpath(expanded)

    if not _drive_exists(normalized):
        return fallback
    if _is_foreign_user_path(normalized):
        return fallback

    return normalized


def _defaults():
    cfg = dict(DEFAULTS)
    cfg["save_dir"] = default_save_dir()
    return cfg


def _read_json(path, what):
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict):
            return data
        L.warning(f"{what}: ожидался объект JSON, получено {type(data).__name__}")
    except FileNotFoundError:
        pass
    except (OSError, json.JSONDecodeError) as exc:
        L.warning(f"Ошибка чтения {what} ({exc!r}) — использованы значения по умолчанию")
    return {}


def _write_json(path, data, what):
    """Атомарная запись JSON: временный файл + замена."""
    directory = os.path.dirname(path) or "."
    try:
        os.makedirs(directory, exist_ok=True)
        fd, tmp = tempfile.mkstemp(prefix=".tmp_", suffix=".json", dir=directory)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
                f.write("\n")
            os.replace(tmp, path)
        except Exception:
            try:
                os.remove(tmp)
            except OSError:
                pass
            raise
        return True
    except OSError as exc:
        L.error(f"Ошибка сохранения {what}: {exc!r}")
        return False


def load():
    cfg = _defaults()
    data = _read_json(CONFIG_PATH, "config.json")
    for key in DEFAULTS:
        if key in data:
            cfg[key] = data[key]

    cfg["save_dir"] = normalize_path(cfg.get("save_dir"))

    # Приводим типы, чтобы повреждённый config.json не ломал приложение.
    if cfg.get("format") not in ("png", "jpg", "jpeg"):
        cfg["format"] = DEFAULTS["format"]
    if cfg["format"] == "jpeg":
        cfg["format"] = "jpg"
    try:
        cfg["jpeg_quality"] = max(1, min(100, int(cfg.get("jpeg_quality", 100))))
    except (TypeError, ValueError):
        cfg["jpeg_quality"] = 100
    for key in (
        "copy_to_clipboard", "auto_save", "hotkey_printscreen",
        "hotkey_region", "minimize_to_tray", "start_in_tray",
    ):
        cfg[key] = bool(cfg.get(key, DEFAULTS[key]))
    if not str(cfg.get("filename_template") or "").strip():
        cfg["filename_template"] = DEFAULTS["filename_template"]

    return cfg


def save(cfg):
    cfg = dict(cfg)
    cfg["save_dir"] = normalize_path(cfg.get("save_dir"))
    return _write_json(CONFIG_PATH, cfg, "config.json")


def load_tool_widths():
    widths = dict(TOOL_WIDTHS_DEFAULTS)
    try:
        with open(TOOL_WIDTHS_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
    except FileNotFoundError:
        try:
            save_tool_widths(widths)
        except Exception as exc:
            L.warning(f"Не удалось создать tool_widths.json: {exc!r}")
        return widths
    except (OSError, json.JSONDecodeError) as exc:
        L.warning(f"Ошибка чтения tool_widths.json ({exc!r}) — использованы значения по умолчанию")
        return widths

    if isinstance(data, dict):
        for key, value in data.items():
            if key in widths and isinstance(value, (int, float)):
                widths[key] = int(value)
    return widths


def save_tool_widths(widths):
    return _write_json(TOOL_WIDTHS_PATH, widths, "tool_widths.json")
