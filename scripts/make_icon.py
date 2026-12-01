"""Генерирует assets/icon.ico из той же геометрии, что и значок в трее.

Запуск: python scripts/make_icon.py
"""

from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "assets" / "icon.ico"
SIZES = [(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)]


def draw_icon(size=256):
    scale = size / 64.0

    def s(value):
        return int(round(value * scale))

    image = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle(
        [s(4), s(4), s(60), s(60)], radius=s(10), fill="#1e1e1e"
    )
    draw.rounded_rectangle(
        [s(10), s(16), s(54), s(50)],
        radius=s(6),
        outline="#00d4aa",
        width=max(1, s(4)),
        fill="#121212",
    )
    draw.polygon(
        [
            (s(22), s(36)),
            (s(30), s(36)),
            (s(32), s(30)),
            (s(40), s(30)),
            (s(42), s(36)),
            (s(46), s(36)),
            (s(46), s(44)),
            (s(22), s(44)),
        ],
        fill="#00d4aa",
    )
    return image


def main():
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    icon = draw_icon(256)
    icon.save(OUTPUT, format="ICO", sizes=SIZES)
    print(f"written {OUTPUT}")


if __name__ == "__main__":
    main()
