"""Пути приложения.

По умолчанию приложение остаётся портативным: config.json, logs и
tool_widths.json лежат в корне проекта. Если папка проекта недоступна для
записи (например, программа установлена в Program Files), данные
автоматически переносятся в %APPDATA%\\ScreenShoter.
"""

import os
import sys
import tempfile

IS_FROZEN = bool(getattr(sys, "frozen", False))

if IS_FROZEN:
    # PyInstaller: sys.executable — это ScreenShoter.exe, а ресурсы лежат
    # в _internal (sys._MEIPASS). Данные пишем рядом с exe, а не в _internal.
    APP_DIR = os.path.dirname(os.path.abspath(sys.executable))
    BUNDLE_DIR = getattr(sys, "_MEIPASS", APP_DIR)
else:
    # paths.py лежит в src/core, а данные приложения — в корне проекта.
    _PACKAGE_DIR = os.path.dirname(os.path.abspath(__file__))
    APP_DIR = os.path.dirname(os.path.dirname(_PACKAGE_DIR))
    BUNDLE_DIR = APP_DIR

APP_NAME = "ScreenShoter"

_data_dir = None


def _probe(path):
    """Проверяет, что в папку действительно можно писать."""
    try:
        os.makedirs(path, exist_ok=True)
        probe = os.path.join(path, ".write_test_%d" % os.getpid())
        with open(probe, "w", encoding="utf-8") as f:
            f.write("ok")
        os.remove(probe)
        return True
    except OSError:
        return False


def _fallback_dir():
    base = os.environ.get("APPDATA") or os.environ.get("LOCALAPPDATA")
    if not base:
        base = os.path.join(os.path.expanduser("~"), "AppData", "Roaming")
    return os.path.join(base, APP_NAME)


def data_dir():
    """Папка для изменяемых данных приложения."""
    global _data_dir
    if _data_dir is not None:
        return _data_dir

    override = os.environ.get("SCREENSHOTER_DATA_DIR")
    if override:
        override = os.path.expandvars(os.path.expanduser(override))
        if _probe(override):
            _data_dir = os.path.abspath(override)
            return _data_dir

    if _probe(APP_DIR):
        _data_dir = APP_DIR
    else:
        fallback = _fallback_dir()
        if _probe(fallback):
            _data_dir = fallback
        else:
            _data_dir = tempfile.gettempdir()
    return _data_dir


def logs_dir():
    path = os.path.join(data_dir(), "logs")
    try:
        os.makedirs(path, exist_ok=True)
        return path
    except OSError:
        fallback = os.path.join(tempfile.gettempdir(), APP_NAME + "_logs")
        os.makedirs(fallback, exist_ok=True)
        return fallback


def config_path():
    return os.path.join(data_dir(), "config.json")


def tool_widths_path():
    return os.path.join(data_dir(), "tool_widths.json")


def pictures_dir():
    """Системная папка «Изображения» (учитывает OneDrive/переопределение)."""
    try:
        import winreg

        key_path = r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders"
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path) as key:
            value, _ = winreg.QueryValueEx(key, "My Pictures")
        value = os.path.expandvars(os.path.expanduser(str(value)))
        if value and os.path.isabs(value):
            return value
    except Exception:
        pass
    return os.path.join(os.path.expanduser("~"), "Pictures")


def default_save_dir():
    return os.path.join(pictures_dir(), APP_NAME)
