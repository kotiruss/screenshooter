import ctypes
import os
import sys
import time

import logger as L

APP_DIR = os.path.dirname(os.path.abspath(__file__))
PID_FILE = os.path.join(APP_DIR, "instance.pid")

PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
PROCESS_TERMINATE = 0x0001

_kernel32 = ctypes.windll.kernel32
_kernel32.OpenProcess.restype = ctypes.c_void_p
_kernel32.OpenProcess.argtypes = [ctypes.c_uint32, ctypes.c_int, ctypes.c_uint32]
_kernel32.QueryFullProcessImageNameW.restype = ctypes.c_int
_kernel32.QueryFullProcessImageNameW.argtypes = [
    ctypes.c_void_p, ctypes.c_uint32, ctypes.c_wchar_p, ctypes.POINTER(ctypes.c_uint32),
]
_kernel32.TerminateProcess.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
_kernel32.CloseHandle.argtypes = [ctypes.c_void_p]


def _is_our_process(pid):
    h = _kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION | PROCESS_TERMINATE, False, pid)
    if not h:
        return False
    try:
        size = ctypes.c_uint32(2048)
        buf = ctypes.create_unicode_buffer(2048)
        if not _kernel32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)):
            return False
        name = os.path.basename(buf.value).lower()
        if name.startswith("python") and name.endswith(".exe"):
            return True
        current = os.path.basename(sys.executable).lower()
        return bool(current) and name == current
    finally:
        _kernel32.CloseHandle(h)


def _kill_pid(pid):
    h = _kernel32.OpenProcess(PROCESS_TERMINATE, False, pid)
    if not h:
        return False
    try:
        return bool(_kernel32.TerminateProcess(h, 0))
    finally:
        _kernel32.CloseHandle(h)


def ensure_single_instance():
    if os.path.exists(PID_FILE):
        try:
            with open(PID_FILE, "r", encoding="utf-8") as f:
                data = f.read().strip()
            pid = int(data) if data else None
        except (OSError, ValueError) as exc:
            L.warning(f"Не удалось прочитать instance.pid ({exc!r})")
            pid = None
        if pid and _is_our_process(pid):
            L.info(f"Обнаружен запущенный экземпляр (PID {pid}) — завершаю его")
            _kill_pid(pid)
            for _ in range(40):
                if not _is_our_process(pid):
                    break
                time.sleep(0.05)
        elif pid:
            L.info(f"instance.pid указывает на PID {pid}, но это не процесс python/pythonw — не трогаю")
    else:
        L.info("instance.pid отсутствует — запускается первый экземпляр")
    try:
        with open(PID_FILE, "w", encoding="utf-8") as f:
            f.write(str(os.getpid()))
        L.info(f"Записан PID {os.getpid()} в instance.pid")
    except OSError as exc:
        L.error(f"Не удалось записать instance.pid: {exc!r}")


def remove_pid_file():
    try:
        with open(PID_FILE, "r", encoding="utf-8") as f:
            data = f.read().strip()
        if data:
            try:
                if int(data) != os.getpid():
                    return
            except ValueError:
                pass
    except OSError:
        return
    try:
        os.remove(PID_FILE)
        L.info("instance.pid удалён")
    except OSError:
        pass