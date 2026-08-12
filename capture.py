import ctypes
import os
import struct
from datetime import datetime

from PIL import Image
from mss import MSS

import logger as L

CF_DIB = 8
GMEM_MOVEABLE = 0x0002
SM_XVIRTUALSCREEN = 76
SM_YVIRTUALSCREEN = 77
SM_CXVIRTUALSCREEN = 78
SM_CYVIRTUALSCREEN = 79

_DPI_SET = False


def set_dpi_aware():
    global _DPI_SET
    if _DPI_SET:
        return
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass
    _DPI_SET = True


def virtual_screen():
    user32 = ctypes.windll.user32
    return (
        user32.GetSystemMetrics(SM_XVIRTUALSCREEN),
        user32.GetSystemMetrics(SM_YVIRTUALSCREEN),
        user32.GetSystemMetrics(SM_CXVIRTUALSCREEN),
        user32.GetSystemMetrics(SM_CYVIRTUALSCREEN),
    )


def dpi_awareness():
    """Уровень DPI-осведомлённости процесса: 0 — unaware, 1 — system, 2 — per-monitor."""
    try:
        level = ctypes.c_int()
        if ctypes.windll.shcore.GetProcessDpiAwareness(0, ctypes.byref(level)) == 0:
            return level.value
    except Exception:
        pass
    return -1


def get_dpi_scale():
    """Коэффициент масштабирования дисплея (DPI/96). 1.0 — 100%, 1.25 — 125% и т.д."""
    try:
        dpi = ctypes.windll.user32.GetDpiForSystem()
        if dpi > 0:
            return dpi / 96.0
    except Exception:
        pass
    try:
        hdc = ctypes.windll.user32.GetDC(0)
        try:
            dpi = ctypes.windll.gdi32.GetDeviceCaps(hdc, 88)  # LOGPIXELSX
        finally:
            ctypes.windll.user32.ReleaseDC(0, hdc)
        if dpi > 0:
            return dpi / 96.0
    except Exception:
        pass
    return 1.0


def log_dpi_state():
    vx, vy, vw, vh = virtual_screen()
    L.info(
        f"DPI-состояние: awareness={dpi_awareness()} (0=unaware, 1=system, 2=per-monitor), "
        f"scale={get_dpi_scale():.3f} (DPI={round(get_dpi_scale() * 96)}), "
        f"виртуальный экран=({vx}, {vy}) {vw}x{vh}"
    )


def capture_all():
    set_dpi_aware()
    with MSS() as sct:
        shot = sct.grab(sct.monitors[0])
        img = Image.frombytes("RGB", shot.size, shot.rgb)
    vx, vy, vw, vh = virtual_screen()
    L.info(
        f"Экран захвачен: {img.size[0]}x{img.size[1]}, awareness={dpi_awareness()}, "
        f"scale={get_dpi_scale():.3f}, виртуальный экран=({vx}, {vy}) {vw}x{vh}"
    )
    return img


def save_image(img, save_dir, template, fmt="png", quality=100):
    if fmt == "jpg":
        ext = "jpg"
    else:
        ext = "png"
    name = datetime.now().strftime(template) + "." + ext
    path = os.path.join(save_dir, name)
    path = os.path.abspath(path)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    if ext == "png":
        img.save(path, format="PNG")
    else:
        img.save(path, format="JPEG", quality=quality)
    return path


def copy_to_clipboard(image):
    user32 = ctypes.windll.user32
    kernel32 = ctypes.windll.kernel32
    kernel32.GlobalAlloc.restype = ctypes.c_void_p
    kernel32.GlobalLock.restype = ctypes.c_void_p
    kernel32.GlobalAlloc.argtypes = [ctypes.c_uint, ctypes.c_size_t]
    kernel32.GlobalLock.argtypes = [ctypes.c_void_p]
    kernel32.GlobalUnlock.argtypes = [ctypes.c_void_p]
    user32.SetClipboardData.argtypes = [ctypes.c_uint, ctypes.c_void_p]
    user32.SetClipboardData.restype = ctypes.c_void_p
    user32.OpenClipboard.argtypes = [ctypes.c_void_p]
    img = image.convert("RGBA")
    w, h = img.size
    row = w * 4
    raw = img.tobytes("raw", "BGRA")
    rows = [raw[i : i + row] for i in range(0, len(raw), row)]
    rows.reverse()
    bgra = b"".join(rows)
    header = struct.pack("<IiiHHIIiiII", 40, w, h, 1, 32, 0, len(bgra), 2835, 2835, 0, 0)
    data = header + bgra
    if not user32.OpenClipboard(None):
        raise RuntimeError("Буфер обмена занят другой программой")
    try:
        user32.EmptyClipboard()
        hmem = kernel32.GlobalAlloc(GMEM_MOVEABLE, len(data))
        if not hmem:
            raise RuntimeError("GlobalAlloc failed")
        ptr = kernel32.GlobalLock(hmem)
        try:
            ctypes.memmove(ptr, data, len(data))
        finally:
            kernel32.GlobalUnlock(hmem)
        if not user32.SetClipboardData(CF_DIB, hmem):
            raise RuntimeError("SetClipboardData failed")
    finally:
        user32.CloseClipboard()