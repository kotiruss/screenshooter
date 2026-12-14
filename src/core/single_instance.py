"""Контроль единственного экземпляра приложения.

В instance.pid сохраняется JSON: PID, путь к исполняемому файлу и время
создания процесса. Время создания защищает от ситуации, когда после
перезагрузки Windows PID достался совершенно другой программе.
"""

import ctypes
import json
import os
import sys
import time
from ctypes import wintypes

from src.core import logger as L
from src.core import paths

PID_FILE = os.path.join(paths.logs_dir(), "instance.pid")

PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
PROCESS_TERMINATE = 0x0001


class _FILETIME(ctypes.Structure):
    _fields_ = [
        ("dwLowDateTime", wintypes.DWORD),
        ("dwHighDateTime", wintypes.DWORD),
    ]


def _load_kernel32():
    try:
        return ctypes.WinDLL("kernel32", use_last_error=True)
    except Exception:
        return None


_kernel32 = _load_kernel32()

if _kernel32 is not None:
    _kernel32.OpenProcess.restype = ctypes.c_void_p
    _kernel32.OpenProcess.argtypes = [
        ctypes.c_uint32, ctypes.c_int, ctypes.c_uint32,
    ]
    _kernel32.QueryFullProcessImageNameW.restype = ctypes.c_int
    _kernel32.QueryFullProcessImageNameW.argtypes = [
        ctypes.c_void_p, ctypes.c_uint32, ctypes.c_wchar_p,
        ctypes.POINTER(ctypes.c_uint32),
    ]
    _kernel32.GetProcessTimes.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(_FILETIME),
        ctypes.POINTER(_FILETIME),
        ctypes.POINTER(_FILETIME),
        ctypes.POINTER(_FILETIME),
    ]
    _kernel32.TerminateProcess.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
    _kernel32.CloseHandle.argtypes = [ctypes.c_void_p]


def _process_info(pid):
    """Возвращает (путь_к_exe, время_создания) или None."""
    if _kernel32 is None:
        return None
    handle = _kernel32.OpenProcess(
        PROCESS_QUERY_LIMITED_INFORMATION, False, int(pid)
    )
    if not handle:
        return None
    try:
        size = ctypes.c_uint32(2048)
        buf = ctypes.create_unicode_buffer(2048)
        if not _kernel32.QueryFullProcessImageNameW(
            handle, 0, buf, ctypes.byref(size)
        ):
            return None
        exe = buf.value

        created = _FILETIME()
        exited = _FILETIME()
        kernel = _FILETIME()
        user = _FILETIME()
        if not _kernel32.GetProcessTimes(
            handle,
            ctypes.byref(created),
            ctypes.byref(exited),
            ctypes.byref(kernel),
            ctypes.byref(user),
        ):
            created_at = None
        else:
            created_at = (
                int(created.dwHighDateTime) << 32
            ) | int(created.dwLowDateTime)

        return exe, created_at
    finally:
        _kernel32.CloseHandle(handle)


def own_start_time():
    info = _process_info(os.getpid())
    return info[1] if info else None


def _same_executable(actual, expected):
    try:
        return os.path.normcase(os.path.abspath(actual)) == os.path.normcase(
            os.path.abspath(expected)
        )
    except (OSError, ValueError):
        return False


def _is_our_process(pid, expected_exe=None, expected_started=None):
    info = _process_info(pid)
    if info is None:
        return False
    exe, started = info

    # PID уже занят другим процессом — время создания не совпало.
    if expected_started is not None and started is not None:
        if started != expected_started:
            return False

    name = os.path.basename(exe).lower()
    current = os.path.basename(sys.executable).lower()

    if name.startswith("python") and name.endswith(".exe"):
        return True
    if expected_exe and _same_executable(exe, expected_exe):
        return True
    return bool(current) and name == current


def _kill_pid(pid):
    if _kernel32 is None:
        return False
    handle = _kernel32.OpenProcess(PROCESS_TERMINATE, False, int(pid))
    if not handle:
        return False
    try:
        return bool(_kernel32.TerminateProcess(handle, 0))
    finally:
        _kernel32.CloseHandle(handle)


def _read_state():
    """Читает instance.pid; поддерживает старый формат (просто число)."""
    try:
        with open(PID_FILE, "r", encoding="utf-8") as f:
            raw = f.read().strip()
    except OSError:
        return {}
    if not raw:
        return {}
    try:
        data = json.loads(raw)
    except ValueError:
        data = None
    if isinstance(data, dict):
        try:
            return {
                "pid": int(data.get("pid")),
                "exe": data.get("exe") or "",
                "started": data.get("started"),
            }
        except (TypeError, ValueError):
            return {}
    try:
        return {"pid": int(raw), "exe": "", "started": None}
    except ValueError:
        return {}


def _write_state():
    info = _process_info(os.getpid())
    state = {
        "pid": os.getpid(),
        "exe": sys.executable,
        "started": info[1] if info else None,
    }
    try:
        os.makedirs(os.path.dirname(PID_FILE), exist_ok=True)
        with open(PID_FILE, "w", encoding="utf-8") as f:
            json.dump(state, f, ensure_ascii=False, indent=2)
        L.info("Записан PID %d в instance.pid" % os.getpid())
    except OSError as exc:
        L.error("Не удалось записать instance.pid: %r" % (exc,))


def ensure_single_instance():
    if os.path.exists(PID_FILE):
        state = _read_state()
        pid = state.get("pid")
        if not pid:
            L.warning("instance.pid повреждён — будет перезаписан")
        elif pid == os.getpid():
            L.info("instance.pid уже указывает на текущий процесс")
        elif _is_our_process(pid, state.get("exe"), state.get("started")):
            L.info("Обнаружен запущенный экземпляр (PID %d) — завершаю его" % pid)
            _kill_pid(pid)
            for _ in range(40):
                if not _is_our_process(pid, state.get("exe"), state.get("started")):
                    break
                time.sleep(0.05)
        else:
            L.info(
                "instance.pid указывает на PID %d, но это не наш процесс — не трогаю"
                % pid
            )
    else:
        L.info("instance.pid отсутствует — запускается первый экземпляр")

    _write_state()


def remove_pid_file():
    state = _read_state()
    pid = state.get("pid")
    if pid and pid != os.getpid():
        return
    try:
        os.remove(PID_FILE)
        L.info("instance.pid удалён")
    except OSError:
        pass
