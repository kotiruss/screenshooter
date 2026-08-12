import importlib.util
import threading
import time

from PIL import Image

import logger as L

_engine = None
_lock = threading.Lock()
_warmup_done = threading.Event()


def is_available():
    """
    Быстрая проверка, установлен ли rapidocr_onnxruntime.
    Не импортирует тяжёлый rapidocr полностью.
    """
    try:
        return importlib.util.find_spec("rapidocr_onnxruntime") is not None
    except Exception:
        return False


def warmup():
    """
    Фоновая предзагрузка RapidOCR: создаёт engine и прогоняет одно
    распознавание на пустой картинке, чтобы при первом реальном OCR
    модели уже были загружены.
    Вызывается в отдельном потоке, не в главном потоке UI.
    """
    t0 = time.perf_counter()

    try:
        if not is_available():
            L.info("OCR прогрев пропущен: rapidocr_onnxruntime не установлен")
            return

        engine = _get_engine()

        import numpy as np

        # Пустое изображение: провоцирует полную загрузку детектора
        # и распознавателя, включая скачивание моделей при первом запуске.
        blank = np.zeros((64, 64, 3), dtype=np.uint8)
        engine(blank)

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


def _get_engine():
    """
    Лениво создаёт RapidOCR engine один раз.
    Выполняется в рабочем потоке, не в главном потоке UI.
    """
    global _engine

    with _lock:
        if _engine is None:
            from rapidocr_onnxruntime import RapidOCR

            _engine = RapidOCR()

        return _engine


def recognize_text(pil_img):
    """
    Распознаёт текст на PIL-изображении с помощью RapidOCR.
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

    engine = _get_engine()

    res, _ = engine(arr)

    if not res:
        return "", int((time.perf_counter() - t0) * 1000)

    lines = []
    for line in res:
        text = str(line[1]).strip()
        if text:
            lines.append(text)

    result = "\n".join(lines)
    elapsed_ms = int((time.perf_counter() - t0) * 1000)

    return result, elapsed_ms
