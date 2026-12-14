"""OCR-движок.

numpy, OpenCV и pytesseract импортируются лениво: приложение должно
запускаться, даже если эти необязательные пакеты не установились.
Tesseract ищется в комплекте (tessdata\\tesseract\\tesseract.exe), в PATH,
по переменной TESSERACT_CMD и в типовых папках установки.
"""

import ctypes
import gc
import os
import platform
import re
import shutil
import subprocess
import time
from ctypes import wintypes

from src.core import logger as L
from src.core import paths

_np = None
_cv2 = None
_pytesseract = None
_deps_checked = False

_tesseract_checked = False
_tesseract_exe = None
_tesseract_langs = "eng"
_tessdata_dir = None


# --------------------------------------------------------------------------
# Ленивая загрузка необязательных зависимостей
# --------------------------------------------------------------------------

def _ensure_deps():
    global _np, _cv2, _pytesseract, _deps_checked
    if _deps_checked:
        return _np is not None
    _deps_checked = True
    try:
        import cv2
        import numpy as np
        import pytesseract
    except Exception as exc:
        L.warning("OCR-модули недоступны (numpy/opencv/pytesseract): %r" % (exc,))
        return False
    _np = np
    _cv2 = cv2
    _pytesseract = pytesseract
    return True


# --------------------------------------------------------------------------
# Поиск Tesseract
# --------------------------------------------------------------------------

def _find_tessdata():
    """Папка с .traineddata: сначала комплектная, затем внешняя."""
    candidates = [
        os.path.join(paths.BUNDLE_DIR, "tessdata"),
        os.path.join(paths.APP_DIR, "tessdata"),
        os.path.join(paths.BUNDLE_DIR, "tessdata", "tesseract", "tessdata"),
        os.path.join(paths.APP_DIR, "tessdata", "tesseract", "tessdata"),
        os.environ.get("TESSDATA_PREFIX", ""),
    ]
    for directory in candidates:
        if not directory or not os.path.isdir(directory):
            continue
        try:
            names = os.listdir(directory)
        except OSError:
            continue
        if any(name.lower().endswith(".traineddata") for name in names):
            return directory
    return None


def _find_tesseract_exe():
    candidates = [
        os.environ.get("TESSERACT_CMD", ""),
        os.path.join(paths.BUNDLE_DIR, "tessdata", "tesseract", "tesseract.exe"),
        os.path.join(paths.APP_DIR, "tessdata", "tesseract", "tesseract.exe"),
        shutil.which("tesseract") or "",
    ]
    if platform.system() == "Windows":
        program_files = os.environ.get("ProgramFiles", r"C:\Program Files")
        program_files_x86 = os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")
        local_appdata = os.environ.get("LOCALAPPDATA", "")
        candidates.extend(
            [
                os.path.join(program_files, "Tesseract-OCR", "tesseract.exe"),
                os.path.join(program_files_x86, "Tesseract-OCR", "tesseract.exe"),
                os.path.join(
                    local_appdata, "Programs", "Tesseract-OCR", "tesseract.exe"
                )
                if local_appdata else "",
            ]
        )

    for candidate in candidates:
        if not candidate:
            continue
        candidate = os.path.expandvars(os.path.expanduser(candidate))
        if os.path.isfile(candidate):
            return candidate
    return None


def _choose_languages(tessdata_dir):
    if not tessdata_dir:
        return "eng"
    try:
        names = {
            name[:-len(".traineddata")].lower()
            for name in os.listdir(tessdata_dir)
            if name.lower().endswith(".traineddata")
        }
    except OSError:
        return "eng"
    selected = []
    if "rus" in names:
        selected.append("rus")
    if "eng" in names:
        selected.append("eng")
    return "+".join(selected) if selected else "eng"


def _setup_tesseract():
    """Настраивает pytesseract и TESSDATA_PREFIX. Возвращает путь к exe."""
    global _tesseract_checked, _tesseract_exe, _tesseract_langs, _tessdata_dir
    if _tesseract_checked:
        return _tesseract_exe
    _tesseract_checked = True

    if not _ensure_deps():
        return None

    _tessdata_dir = _find_tessdata()
    if _tessdata_dir:
        os.environ["TESSDATA_PREFIX"] = _tessdata_dir

    _tesseract_langs = _choose_languages(_tessdata_dir)

    exe = _find_tesseract_exe()
    if exe:
        _pytesseract.pytesseract.tesseract_cmd = exe
        _tesseract_exe = exe
        L.info("Tesseract: %s (языки: %s)" % (exe, _tesseract_langs))
    else:
        _tesseract_exe = None
        L.warning("Tesseract не найден: OCR будет недоступен")

    return _tesseract_exe


def is_available():
    """Проверяет, что Tesseract установлен и запускается."""
    if not _ensure_deps():
        return False

    exe = _setup_tesseract()
    if not exe:
        return False

    try:
        kwargs = {}
        if platform.system() == "Windows":
            kwargs["creationflags"] = subprocess.CREATE_NO_WINDOW
        result = subprocess.run(
            [exe, "--version"],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=15,
            **kwargs
        )
        return result.returncode == 0
    except Exception as exc:
        L.warning("Tesseract недоступен: %r" % (exc,))
        return False


# --------------------------------------------------------------------------
# Память
# --------------------------------------------------------------------------

def unload_ocr():
    """Освободить память после OCR: сборка мусора + вытеснение страниц."""
    gc.collect()
    _trim_working_set()


def _trim_working_set():
    """SetProcessWorkingSetSize(-1, -1): просит Windows вытеснить неиспользуемые
    страницы процесса в файл подкачки. Они вернутся в RAM по мере надобности."""
    try:
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.SetProcessWorkingSetSize.argtypes = [
            wintypes.HANDLE, ctypes.c_size_t, ctypes.c_size_t,
        ]
        k32.SetProcessWorkingSetSize.restype = wintypes.BOOL
        handle = ctypes.windll.kernel32.GetCurrentProcess()
        k32.SetProcessWorkingSetSize(handle, ctypes.c_size_t(-1), ctypes.c_size_t(-1))
    except Exception:
        pass


# --------------------------------------------------------------------------
# Распознавание
# --------------------------------------------------------------------------

def _preprocess_image(pil_img):
    """
    Продвинутый конвейер предобработки изображений для максимального качества OCR:
    1. Конвертация в grayscale
    2. Увеличение разрешения (upscaling) при малом размере
    3. Шумоподавление (fastNlMeansDenoising)
    4. Увеличение локального контраста (CLAHE)
    5. Бинаризация по Оцу
    6. Выравнивание угла (Deskewing)
    """
    img = pil_img.convert("RGB")
    image_np = _np.array(img)
    if image_np.size == 0:
        return image_np

    gray = _cv2.cvtColor(image_np, _cv2.COLOR_RGB2GRAY)

    h, w = gray.shape[:2]
    if h <= 0 or w <= 0:
        return gray

    if h < 40 or w < 100:
        gray = _cv2.resize(gray, (w * 2, h * 2), interpolation=_cv2.INTER_CUBIC)

    denoised = _cv2.fastNlMeansDenoising(
        gray, h=10, templateWindowSize=7, searchWindowSize=21
    )

    clahe = _cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
    contrasted = clahe.apply(denoised)

    _, thresh = _cv2.threshold(
        contrasted, 0, 255, _cv2.THRESH_BINARY + _cv2.THRESH_OTSU
    )

    coords = _np.column_stack(_np.where(thresh < 255))
    if len(coords) > 10:
        angle = _cv2.minAreaRect(coords)[-1]
        if angle < -45:
            angle = -(90 + angle)
        else:
            angle = -angle
        if abs(angle) > 0.5 and abs(angle) < 15:
            (hh, ww) = thresh.shape
            center = (ww // 2, hh // 2)
            matrix = _cv2.getRotationMatrix2D(center, angle, 1.0)
            thresh = _cv2.warpAffine(
                thresh,
                matrix,
                (ww, hh),
                flags=_cv2.INTER_CUBIC,
                borderMode=_cv2.BORDER_REPLICATE,
            )

    return thresh


def _text_score(text):
    """Оценка «осмысленности» распознанного текста: чем больше букв/цифр
    и чем выше их доля, тем выше балл. Мусор из шума (1-2 символа) получает ~0."""
    if not text or not text.strip():
        return 0
    letters = re.findall(r"[A-Za-zА-Яа-яЁё0-9]", text)
    if not letters:
        return 0
    total = max(1, len(text.strip()))
    return len(letters) + int(10 * len(letters) / total)


def _looks_empty(gray):
    """Однотонная/пустая область: OCR там нечего читать, и шум даёт мусор."""
    if gray.size == 0:
        return True
    if gray.std() < 8:
        return True
    if len(_np.unique(gray)) < 16:
        return True
    return False


def _ocr_once(image, psm):
    config = "--oem 1 --psm %d" % psm
    return _pytesseract.image_to_string(
        image, lang=_tesseract_langs, config=config
    ).strip()


def recognize_text(pil_img):
    """
    Распознаёт текст на PIL-изображении с помощью Tesseract 5.x.
    Возвращает:
        text: str
        elapsed_ms: int

    Стратегия:
    1. Пустые/однотонные области возвращаются сразу без запуска tesseract
       (быстро и без мусора из шума).
    2. Мелкие кропы увеличиваются, чтобы tesseract различал мелкий текст.
    3. Основная попытка — проверенный конвейер (denoise + CLAHE + Otsu + deskew),
       затем исходный grayscale с разными режимами страницы PSM
       (3 — авто, 6 — блок, 7 — строка, 11 — произвольный) и инвертированные кадры.
    4. Лучший результат выбирается по оценке «осмысленности» без раннего выхода.
    """
    t0 = time.perf_counter()

    if not _ensure_deps() or not _setup_tesseract():
        return "", int((time.perf_counter() - t0) * 1000)

    try:
        img = pil_img.convert("RGB")
        image_np = _np.array(img)
        if image_np.size == 0:
            return "", 0

        gray = _cv2.cvtColor(image_np, _cv2.COLOR_RGB2GRAY)

        if _looks_empty(gray):
            return "", int((time.perf_counter() - t0) * 1000)

        h, w = gray.shape[:2]
        if h < 40 or w < 100:
            gray = _cv2.resize(gray, (w * 2, h * 2), interpolation=_cv2.INTER_CUBIC)

        # Мелкий текст (например, жирный заголовок + мелкая подпись):
        # увеличиваем кроп, чтобы tesseract мог разбить смешанный макет
        # и различить мелкие символы. Без апскейла tesseract не находит
        # текст в макетах с сильно различающимся размером шрифта.
        if h < 250:
            scale = min(6, max(2, -(-300 // max(1, h))))
            h, w = gray.shape[:2]
            # Ограничение пиков памяти: итоговый кроп не шире 4000 px
            # и не больше 8 МП, иначе снижение коэффициента пошагово.
            MAX_W = 4000
            MAX_PX = 8000000
            while scale > 1 and (w * scale > MAX_W or w * h * scale * scale > MAX_PX):
                scale -= 1
            gray = _cv2.resize(
                gray,
                (w * scale, h * scale),
                interpolation=_cv2.INTER_CUBIC,
            )
            L.info(
                "OCR: кроп увеличен в %d раз (%dx%d → %dx%d)"
                % (scale, w, h, w * scale, h * scale)
            )

        best_text = ""
        best_score = 0

        attempts = [
            ("pipeline", _preprocess_image(pil_img), 6),
            ("gray3", gray, 3),
            ("gray6", gray, 6),
            ("gray7", gray, 7),
            ("gray11", gray, 11),
            ("inv6", _cv2.bitwise_not(gray), 6),
            ("inv7", _cv2.bitwise_not(gray), 7),
        ]

        for name, image, psm in attempts:
            if image is None or image.size == 0:
                continue
            try:
                text = _ocr_once(image, psm)
            except Exception as exc:
                L.warning(
                    "OCR: попытка %s psm%d не удалась: %r" % (name, psm, exc)
                )
                continue
            score = _text_score(text)
            L.info(
                "OCR: попытка %s psm%d → score=%d, символов=%d"
                % (name, psm, score, len(text))
            )
            if score > best_score:
                best_text, best_score = text, score

        L.info("OCR: лучший результат — попытка со score=%d" % best_score)

        # Слабые результаты (1-2 символа шума) считаем пустыми.
        text = best_text if best_score >= 3 else ""
    except Exception as exc:
        L.exception("Ошибка распознавания Tesseract OCR: %r" % (exc,))
        text = ""

    elapsed_ms = int((time.perf_counter() - t0) * 1000)
    return text, elapsed_ms
