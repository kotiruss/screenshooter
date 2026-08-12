from PIL import ImageFont

_FONT_CACHE = {}

def _get_font(size):
    f = _FONT_CACHE.get(size)
    if f is None:
        try:
            f = ImageFont.truetype("arial.ttf", size)
        except Exception:
            f = ImageFont.load_default()
        _FONT_CACHE[size] = f
    return f
