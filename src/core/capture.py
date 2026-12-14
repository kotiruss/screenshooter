import ctypes
import gc
import os
import struct
import time
from datetime import datetime

import mss
from PIL import Image

from src.core import logger as L
from src.core import paths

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


def capture_all(attempts=3, delay=0.25):
    """Захват всего экрана в PIL-изображение.

    Декодирование BGRA→RGB выполняется raw-декодером PIL одним проходом
    (без свойства mss .rgb, которое аллоцирует несколько полноразмерных
    буферов). При нехватке памяти (MemoryError/OSError) повторяет попытку:
    между попытками освобождает память через gc.collect().
    """
    set_dpi_aware()
    last_exc = None
    for attempt in range(1, attempts + 1):
        try:
            with mss.mss() as sct:
                shot = sct.grab(sct.monitors[0])
                stride = shot.size[0] * 4
                img = Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX", stride)
            break
        except (MemoryError, OSError) as exc:
            last_exc = exc
            L.warning(
                f"Захват экрана: попытка {attempt}/{attempts} не удалась: {exc!r}"
            )
            img = None
            gc.collect()
            if attempt < attempts:
                time.sleep(delay)
    else:
        raise last_exc
    vx, vy, vw, vh = virtual_screen()
    L.info(
        f"Экран захвачен: {img.size[0]}x{img.size[1]}, awareness={dpi_awareness()}, "
        f"scale={get_dpi_scale():.3f}, виртуальный экран=({vx}, {vy}) {vw}x{vh}"
    )
    return img


_INVALID_FILENAME_CHARS = set('<>:"/\\|?*')

# Зарезервированные имена устройств Windows (нельзя использовать как имя файла).
_RESERVED_NAMES = {
    "con", "prn", "aux", "nul",
    "com1", "com2", "com3", "com4", "com5", "com6", "com7", "com8", "com9",
    "lpt1", "lpt2", "lpt3", "lpt4", "lpt5", "lpt6", "lpt7", "lpt8", "lpt9",
}


def _sanitize_filename(name):
    """Убирает символы, запрещённые в именах файлов Windows."""
    cleaned = []
    for char in name:
        if char in _INVALID_FILENAME_CHARS or ord(char) < 32:
            cleaned.append("_")
        else:
            cleaned.append(char)
    result = "".join(cleaned).strip().rstrip(".").strip()
    # Ограничение длины с запасом под расширение и суффикс уникальности.
    result = result[:150]
    if not result:
        return "ScreenShoter"
    # "CON.png", "nul.png" и т. п. Windows не создаст.
    if result.split(".")[0].strip().lower() in _RESERVED_NAMES:
        result = "_" + result
    return result


def save_image(img, save_dir, template, fmt="png", quality=100):
    ext = "jpg" if str(fmt).lower() in ("jpg", "jpeg") else "png"

    directory = os.path.expandvars(os.path.expanduser(str(save_dir or "").strip()))
    if not directory:
        directory = paths.default_save_dir()
    directory = os.path.abspath(directory)

    try:
        name = datetime.now().strftime(str(template or ""))
    except (TypeError, ValueError):
        name = datetime.now().strftime("ScreenShoter_%Y-%m-%d_%H-%M-%S")
    name = _sanitize_filename(name)

    os.makedirs(directory, exist_ok=True)
    path = os.path.join(directory, "%s.%s" % (name, ext))

    # Не перезаписываем существующие снимки, сделанные в одну секунду.
    counter = 1
    while os.path.exists(path) and counter <= 999:
        path = os.path.join(directory, "%s_%d.%s" % (name, counter, ext))
        counter += 1

    if ext == "png":
        img.save(path, format="PNG")
    else:
        try:
            quality = max(1, min(100, int(quality)))
        except (TypeError, ValueError):
            quality = 100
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
    # Один проход: переворот сверху-вниз силами PIL вместо списка строк + join.
    img = image.convert("RGBA").transpose(Image.FLIP_TOP_BOTTOM)
    w, h = img.size
    bgra = img.tobytes("raw", "BGRA")
    header = struct.pack("<IiiHHIIiiII", 40, w, h, 1, 32, 0, len(bgra), 2835, 2835, 0, 0)
    if not user32.OpenClipboard(None):
        raise RuntimeError("Буфер обмена занят другой программой")
    try:
        user32.EmptyClipboard()
        hmem = kernel32.GlobalAlloc(GMEM_MOVEABLE, len(header) + len(bgra))
        if not hmem:
            raise RuntimeError("GlobalAlloc failed")
        ptr = kernel32.GlobalLock(hmem)
        try:
            ctypes.memmove(ptr, header, len(header))
            ctypes.memmove(ptr + len(header), bgra, len(bgra))
        finally:
            kernel32.GlobalUnlock(hmem)
        if not user32.SetClipboardData(CF_DIB, hmem):
            raise RuntimeError("SetClipboardData failed")
    finally:
        user32.CloseClipboard()
