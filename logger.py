import glob
import logging
import os
from datetime import datetime

APP_DIR = os.path.dirname(os.path.abspath(__file__))
LOG_DIR = os.path.join(APP_DIR, "logs")
KEEP_SESSIONS = 30

_NAME = "screenschoter"
_initialized = False

_FORMAT = "[%(asctime)s.%(msecs)03d] [%(levelname)s] %(message)s"
_DATEFMT = "%Y-%m-%d %H:%M:%S"


def setup():
    global _initialized
    if _initialized:
        return
    _initialized = True
    os.makedirs(LOG_DIR, exist_ok=True)
    log = logging.getLogger(_NAME)
    log.setLevel(logging.INFO)
    if not log.handlers:
        fname = os.path.join(
            LOG_DIR,
            f"session_{datetime.now().strftime('%Y-%m-%d_%H-%M-%S')}_{os.getpid()}.log",
        )
        formatter = logging.Formatter(_FORMAT, _DATEFMT)
        fh = logging.FileHandler(fname, encoding="utf-8")
        fh.setLevel(logging.INFO)
        fh.setFormatter(formatter)
        log.addHandler(fh)
        sh = logging.StreamHandler()
        sh.setLevel(logging.INFO)
        sh.setFormatter(formatter)
        log.addHandler(sh)
        info(f"Лог-файл сессии: {fname}")
    _cleanup()


def _cleanup():
    try:
        files = sorted(glob.glob(os.path.join(LOG_DIR, "session_*.log")))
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
    return logging.getLogger(f"{_NAME}.{name}")