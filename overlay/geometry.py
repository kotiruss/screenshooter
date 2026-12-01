import math

from .fonts import _get_font


class GeometryMixin:
    def _clamp(self, value, min_value, max_value):
        return min(max(value, min_value), max_value)

    def _point_in_rect(self, x, y, rect):
        x0, y0, x1, y1 = rect
        return x0 <= x <= x1 and y0 <= y <= y1

    @staticmethod
    def _text_bbox(text, size):
        font = _get_font(size)
        if "\n" not in text:
            return font.getbbox(text)
        lines = text.split("\n")
        spacing = 4
        line_spacing = font.getbbox("A")[3] + spacing
        bbs = [font.getbbox(line) for line in lines]
        return (
            min(bb[0] for bb in bbs),
            bbs[0][1],
            max(bb[2] for bb in bbs),
            (len(lines) - 1) * line_spacing + bbs[-1][3],
        )

    @staticmethod
    def _dist_pt_seg(px, py, a, b):
        ax, ay = a
        bx, by = b
        dx, dy = bx - ax, by - ay
        if dx == 0 and dy == 0:
            return math.hypot(px - ax, py - ay)
        t = ((px - ax) * dx + (py - ay) * dy) / (dx * dx + dy * dy)
        t = min(max(t, 0.0), 1.0)
        return math.hypot(px - ax - t * dx, py - ay - t * dy)

    @staticmethod
    def _arrow_head(p0, p1, width):
        x0, y0 = p0
        x1, y1 = p1
        ang = math.atan2(y1 - y0, x1 - x0)
        alen = max(width * 4, 14)
        half = alen * 0.45
        p2 = (x1 - alen * math.cos(ang) + half * math.sin(ang),
              y1 - alen * math.sin(ang) - half * math.cos(ang))
        p3 = (x1 - alen * math.cos(ang) - half * math.sin(ang),
              y1 - alen * math.sin(ang) + half * math.cos(ang))
        return [p1, p2, p3]

    @staticmethod
    def _clip_points(points, size):
        w, h = size
        return [(min(max(x, 0), w), min(max(y, 0), h)) for x, y in points]
