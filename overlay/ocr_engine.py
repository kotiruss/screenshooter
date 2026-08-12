import importlib.util
import threading
import time

from PIL import Image

import logger as L

_reader = None
_lock = threading.Lock()
_warmup_done = threading.Event()

OCR_LANGS = ["ru", "en"]


def is_available():
    """
    Быстрая проверка, установлен ли easyocr.
    Не импортирует тяжёлый easyocr полностью.
    """
    try:
        return importlib.util.find_spec("easyocr") is not None
    except Exception:
        return False


def warmup():
    """
    Фоновая предзагрузка EasyOCR: создаёт reader и прогоняет одно
    распознавание на пустой картинке, чтобы при первом реальном OCR
    модели уже были загружены.
    Вызывается в отдельном потоке, не в главном потоке UI.
    """
    t0 = time.perf_counter()

    try:
        if not is_available():
            L.info("OCR прогрев пропущен: easyocr не установлен")
            return

        reader = _get_reader()

        import numpy as np

        # Пустое изображение: провоцирует полную загрузку детектора
        # и распознавателя, включая скачивание моделей при первом запуске.
        blank = np.zeros((64, 64, 3), dtype=np.uint8)
        reader.readtext(blank, detail=1)

    except Exception as exc:
        L.warning(f"OCR прогрев не удался: {exc!r}")

    finally:
        _warmup_done.set()

    L.info(f"OCR прогрет за {(time.perf_counter() - t0) * 1000:.0f} мс")


def start_warmup():
    """
    Запускает фоновый прогрев OCR в отдельном daemon-потоке.
    Безопасно вызывать при старте и перезапуске приложения.
    """
    _warmup_done.clear()
    thread = threading.Thread(target=warmup, daemon=True, name="ocr-warmup")
    thread.start()
    return thread


def is_warmup_done():
    """
    True, когда фоновый прогрев OCR завершён (в т.ч. при неудаче),
    или когда warmup никогда не запускался.
    """
    return _warmup_done.is_set()


def _get_reader():
    """
    Лениво создаёт EasyOCR reader один раз.
    Выполняется в рабочем потоке, не в главном потоке UI.
    """
    global _reader

    with _lock:
        if _reader is None:
            import easyocr

            # gpu=False — безопасный CPU-режим.
            # verbose=False — меньше мусора в консоли/логах.
            _reader = easyocr.Reader(
                OCR_LANGS,
                gpu=False,
                verbose=False,
            )

        return _reader


def recognize_text(pil_img):
    """
    Распознаёт текст на PIL-изображении.
    Возвращает:
        text: str
        elapsed_ms: int
    """
    import numpy as np

    t0 = time.perf_counter()

    img = pil_img.convert("RGB")
    w, h = img.size

    if w <= 0 or h <= 0:
        return "", 0

    # Небольшой upscale для очень маленьких изображений.
    if max(w, h) < 64:
        scale = 64 / max(w, h)
        new_w = max(1, int(w * scale))
        new_h = max(1, int(h * scale))

        img = img.resize(
            (new_w, new_h),
            Image.Resampling.LANCZOS,
        )

    arr = np.asarray(img)

    # EasyOCR/OpenCV обычно ожидает BGR.
    arr = arr[:, :, ::-1].copy()

    reader = _get_reader()

    # detail=1 — возвращает (bbox, text, confidence) для каждого слова.
    # Без координат EasyOCR отдаёт слова по одному, и их нельзя склеить в строки.
    raw = reader.readtext(
        arr,
        detail=1,
    )

    items = []

    for bbox, text, _conf in raw:
        text = str(text).strip()
        if not text:
            continue

        xs = [p[0] for p in bbox]
        ys = [p[1] for p in bbox]

        items.append({
            "text": text,
            "cx": (min(xs) + max(xs)) / 2,
            "cy": sum(ys) / len(ys),
            "h": max(ys) - min(ys),
        })

    result = "\n".join(_group_words_into_lines(items))
    elapsed_ms = int((time.perf_counter() - t0) * 1000)

    return result, elapsed_ms


def _group_words_into_lines(items, tol_ratio=0.5):
    """
    Объединяет слова в строки по вертикальному положению.

    EasyOCR часто распознаёт каждое слово отдельным боксом, особенно при
    широких интервалах между словами. Без этой склейки каждая строка
    распадается на «одно слово с новой строки».

    Порог: слово относится к строке, если его центр по Y отличается от
    центра строки не более чем на tol_ratio от высоты бОльшего слова.
    Слова одной строки отличаются по Y на доли высоты, соседние строки —
    минимум на полную высоту.
    """
    if not items:
        return []

    lines = []

    for it in sorted(items, key=lambda w: w["cy"]):
        placed = False

        for line in lines:
            line_cy = sum(w["cy"] for w in line) / len(line)
            line_h = max(w["h"] for w in line)

            if abs(it["cy"] - line_cy) <= max(line_h, it["h"]) * tol_ratio:
                line.append(it)
                placed = True
                break

        if not placed:
            lines.append([it])

    result = []

    for line in lines:
        line.sort(key=lambda w: w["cx"])
        result.append(" ".join(w["text"] for w in line))

    return result
