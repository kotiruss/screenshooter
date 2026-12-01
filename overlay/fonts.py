from PIL import ImageFont

_FONT_CACHE = {}

# Шрифты, которые есть практически в любой версии Windows.
_FONT_NAMES = ("segoeui.ttf", "tahoma.ttf", "arial.ttf", "calibri.ttf", "DejaVuSans.ttf")


def _get_font(size):
    f = _FONT_CACHE.get(size)
    if f is None:
        for name in _FONT_NAMES:
            try:
                f = ImageFont.truetype(name, size)
                break
            except OSError:
                continue
        if f is None:
            try:
                f = ImageFont.load_default(size=size)
            except TypeError:
                # Pillow < 10.1 не принимает size в load_default().
                f = ImageFont.load_default()
        _FONT_CACHE[size] = f
    return f
