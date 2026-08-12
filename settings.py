import json
import os

import logger as L

APP_DIR = os.path.dirname(os.path.abspath(__file__))
CONFIG_PATH = os.path.join(APP_DIR, "config.json")

DEFAULTS = {
    "save_dir": r"C:\Users\User\Desktop\Скрины\ScreenShoter",
    "filename_template": "Скриншот_%Y-%m-%d_%H-%M-%S",
    "format": "png",
    "jpeg_quality": 100,
    "copy_to_clipboard": True,
    "auto_save": True,
    "theme": "dark",
    "hotkey_printscreen": True,
    "hotkey_region": True,
    "region_hotkey_pref": "Ctrl+Shift+A",
    "minimize_to_tray": True,
}

_OLD_SAVE_DIR = os.path.join(os.path.expanduser("~"), "Pictures", "ScreenShoter")


def load():
    cfg = dict(DEFAULTS)
    try:
        with open(CONFIG_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict):
            for k, v in data.items():
                if k in cfg:
                    cfg[k] = v
        if cfg["save_dir"] == _OLD_SAVE_DIR:
            cfg["save_dir"] = DEFAULTS["save_dir"]
    except (OSError, json.JSONDecodeError) as exc:
        L.warning(f"Ошибка чтения config.json ({exc!r}) — использованы настройки по умолчанию")
    return cfg


def save(cfg):
    try:
        with open(CONFIG_PATH, "w", encoding="utf-8") as f:
            json.dump(cfg, f, ensure_ascii=False, indent=2)
    except OSError as exc:
        L.error(f"Ошибка сохранения config.json: {exc!r}")