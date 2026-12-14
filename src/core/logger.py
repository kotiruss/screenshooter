"""Логирование приложения.

Работает и в pythonw.exe, где sys.stderr отсутствует. Файл лога создаётся
в папке данных (рядом с программой или в %APPDATA%\\ScreenShoter).
"""

import glob
import logging
import os
import sys
from datetime import datetime

from src.core import paths

KEEP_SESSIONS = 30

_NAME = "screenschoter"
_initialized = False
_log_path = None

_FORMAT = "[%(asctime)s.%(msecs)03d] [%(levelname)s] %(message)s"
_DATEFMT = "%Y-%m-%d %H:%M:%S"

# Без этого logging пытается писать в sys.stderr и печатает traceback
# внутри обработчика, когда stderr равен None (pythonw).
logging.raiseExceptions = False


def log_path():
    """Путь текущего лог-файла (или None, если файл создать не удалось)."""
    return _log_path


def setup():
    global _initialized, _log_path
    if _initialized:
        return
    _initialized = True

    log = logging.getLogger(_NAME)
    log.setLevel(logging.INFO)
    log.propagate = False

    if log.handlers:
        return

    formatter = logging.Formatter(_FORMAT, _DATEFMT)

    try:
        log_dir = paths.logs_dir()
    except Exception:
        log_dir = None

    if log_dir:
        fname = os.path.join(
            log_dir,
            "session_%s_%d.log"
            % (datetime.now().strftime("%Y-%m-%d_%H-%M-%S"), os.getpid()),
        )
        try:
            fh = logging.FileHandler(fname, encoding="utf-8", errors="replace")
            fh.setLevel(logging.INFO)
            fh.setFormatter(formatter)
            log.addHandler(fh)
            _log_path = fname
        except OSError:
            _log_path = None

    # Консоль есть только при запуске через python.exe / из терминала.
    if sys.stderr is not None:
        try:
            sh = logging.StreamHandler()
            sh.setLevel(logging.INFO)
            sh.setFormatter(formatter)
            log.addHandler(sh)
        except Exception:
            pass

    if not log.handlers:
        log.addHandler(logging.NullHandler())

    if _log_path:
        info("Лог-файл сессии: %s" % _log_path)
    _cleanup(log_dir)


def _cleanup(log_dir):
    if not log_dir:
        return
    try:
        files = sorted(glob.glob(os.path.join(log_dir, "session_*.log")))
        for old in files[:-KEEP_SESSIONS]:
            os.remove(old)
    except OSError:
        pass


def _get():
    if not _initialized:
        setup()
    return logging.getLogger(_NAME)


def info(msg):
    _get().info(msg)


def warning(msg):
    _get().warning(msg)


def error(msg):
    _get().error(msg)


def exception(msg):
    _get().exception(msg)


def child(name):
    return logging.getLogger("%s.%s" % (_NAME, name))
