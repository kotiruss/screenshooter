from PIL import Image, ImageChops, ImageDraw, ImageFilter

from .constants import TEXT_SIZE
from .fonts import _get_font


class RenderingMixin:
    def _render_box_fast(self, box):
        if any(s["type"] in ("eraser", "blur") for s in self._strokes):
            return self._render_box(box, True)
        if self._cache_box != box:
            self._cache_box = box
            for s in self._strokes:
                s["_cache"] = None
        lx, ly, rx, ry = box
        w, h = rx - lx, ry - ly
        if w <= 0 or h <= 0:
            return self._image.crop(box).convert("RGB")
        edits = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        for s in self._strokes:
            layer, off = self._get_layer(s, box)
            if layer is not None:
                edits.alpha_composite(layer, off)
        base = self._base_rgba.crop(box)
        return Image.alpha_composite(base, edits).convert("RGB")

    def _stroke_bounds(self, s):
        t = s["type"]
        if t == "eraser" and s.get("shape") == "rect" and len(s.get("points", [])) >= 2:
            p0, p1 = s["points"][:2]
            m = 2
            return (
                min(p0[0], p1[0]) - m,
                min(p0[1], p1[1]) - m,
                max(p0[0], p1[0]) + m,
                max(p0[1], p1[1]) + m,
            )
        if t in ("pen", "line", "arrow"):
            xs = [p[0] for p in s["points"]]
            ys = [p[1] for p in s["points"]]
            m = s["width"] * 2 + 16
            if t == "arrow":
                m += max(s["width"] * 4, 14)
            return (min(xs) - m, min(ys) - m, max(xs) + m, max(ys) + m)
        if t == "blur":
            if s.get("shape") == "rect" and len(s.get("points", [])) >= 2:
                p0, p1 = s["points"][:2]
                m = 2
                return (
                    min(p0[0], p1[0]) - m,
                    min(p0[1], p1[1]) - m,
                    max(p0[0], p1[0]) + m,
                    max(p0[1], p1[1]) + m,
                )

            xs = [p[0] for p in s["points"]]
            ys = [p[1] for p in s["points"]]
            rad = max(s["width"], s.get("blur_radius", 12) * 2)
            m = rad + 16
            return (min(xs) - m, min(ys) - m, max(xs) + m, max(ys) + m)
        if t in ("rect", "ellipse"):
            p0, p1 = s["points"]
            m = s["width"] * 2 + 16
            return (min(p0[0], p1[0]) - m, min(p0[1], p1[1]) - m,
                    max(p0[0], p1[0]) + m, max(p0[1], p1[1]) + m)
        if t == "text":
            bb = self._text_bbox(s["text"], s.get("size", TEXT_SIZE))
            return (s["x"] + bb[0] - 4, s["y"] + bb[1] - 4,
                    s["x"] + bb[2] + 4, s["y"] + bb[3] + 4)
        return None

    def _get_layer(self, s, box):
        c = s.get("_cache")
        if c is not None and c["box"] == box:
            return c["layer"], c["off"]
        b = self._stroke_bounds(s)
        if b is None:
            s["_cache"] = {"box": box, "layer": None, "off": (0, 0)}
            return None, (0, 0)
        ix0, iy0 = int(max(b[0], box[0])), int(max(b[1], box[1]))
        ix1, iy1 = int(min(b[2], box[2])), int(min(b[3], box[3]))
        if ix1 <= ix0 or iy1 <= iy0:
            s["_cache"] = {"box": box, "layer": None, "off": (0, 0)}
            return None, (0, 0)
        layer = Image.new("RGBA", (ix1 - ix0, iy1 - iy0), (0, 0, 0, 0))
        self._draw_onto(layer, s, (ix0, iy0, ix1, iy1), True)
        off = (ix0 - box[0], iy0 - box[1])
        s["_cache"] = {"box": box, "layer": layer, "off": off}
        return layer, off

    def _render_box(self, box, fast=False):
        lx, ly, rx, ry = box
        w, h = rx - lx, ry - ly
        if w <= 0 or h <= 0:
            return self._image.crop(box).convert("RGB")
        strokes = self._strokes
        if not strokes:
            return self._image.crop(box).convert("RGB")
        size = (w, h)
        base = self._base_rgba.crop(box)

        # Блюр-штрихи размывают сам скриншот, а не рисование поверх.
        blur_strokes = [s for s in strokes if s["type"] == "blur"]

        if blur_strokes:
            key = (box, tuple(id(s) for s in blur_strokes))
            cached = getattr(self, "_blur_base_cache", None)

            if cached is not None and cached[0] == key:
                base = cached[1].copy()
            else:
                for s in blur_strokes:
                    base = self._blur_onto(base, s, box)

                self._blur_base_cache = (key, base.copy())
        elif getattr(self, "_blur_base_cache", None) is not None:
            self._blur_base_cache = None

        has_eraser = any(s["type"] == "eraser" for s in strokes)
        if not has_eraser:
            edits = Image.new("RGBA", size, (0, 0, 0, 0))
            for s in strokes:
                self._draw_onto(edits, s, box, fast)
            return Image.alpha_composite(base, edits).convert("RGB")

        sub_regions = [None] * len(strokes)
        for i, s in enumerate(strokes):
            if s["type"] in ("eraser", "blur"):
                continue
            b = self._stroke_bounds(s)
            if b is None:
                continue
            ix0, iy0 = max(int(b[0]), lx), max(int(b[1]), ly)
            ix1, iy1 = min(int(b[2]), rx), min(int(b[3]), ry)
            if ix1 > ix0 and iy1 > iy0:
                sub_regions[i] = (ix0, iy0, ix1, iy1)

        # Реверсный проход: ластик убирает изменения, созданные ДО него (индекс ниже),
        # и не мешает новым штрихам поверх (индекс выше). Каждый штрих клипится только
        # теми ластиками, которые идут после него в списке.
        clip_img = Image.new("L", size, 255)
        cd = ImageDraw.Draw(clip_img)
        stroke_clips = [None] * len(strokes)

        for i in range(len(strokes) - 1, -1, -1):
            s = strokes[i]
            if s["type"] != "eraser":
                if sub_regions[i] is not None:
                    ix0, iy0, ix1, iy1 = sub_regions[i]
                    stroke_clips[i] = clip_img.crop((ix0 - lx, iy0 - ly, ix1 - lx, iy1 - ly))
                continue

            if s.get("shape") == "rect" and len(s.get("points", [])) >= 2:
                p0, p1 = s["points"][:2]
                ex0 = int(min(max(min(p0[0], p1[0]) - lx, 0), w))
                ey0 = int(min(max(min(p0[1], p1[1]) - ly, 0), h))
                ex1 = int(min(max(max(p0[0], p1[0]) - lx, 0), w))
                ey1 = int(min(max(max(p0[1], p1[1]) - ly, 0), h))
                if ex1 > ex0 and ey1 > ey0:
                    cd.rectangle((ex0, ey0, ex1, ey1), fill=0)
                    orig = self._base_rgba.crop((ex0 + lx, ey0 + ly, ex1 + lx, ey1 + ly))
                    base.paste(orig, (ex0, ey0))
            else:
                pts = [(min(max(x - lx, 0), w), min(max(y - ly, 0), h))
                       for x, y in s["points"]]
                if pts:
                    cd.line(pts, fill=0, width=s["width"], joint="curve")
                    r = s["width"] / 2
                    for px, py in (pts[0], pts[-1]):
                        cd.ellipse((px - r, py - r, px + r, py + r), fill=0)

        out = base
        for i, s in enumerate(strokes):
            if s["type"] == "eraser" or sub_regions[i] is None:
                continue
            ix0, iy0, ix1, iy1 = sub_regions[i]
            layer = Image.new("RGBA", (ix1 - ix0, iy1 - iy0), (0, 0, 0, 0))
            self._draw_onto(layer, s, (ix0, iy0, ix1, iy1), fast)
            layer.putalpha(ImageChops.darker(layer.getchannel("A"), stroke_clips[i]))
            out.alpha_composite(layer, (ix0 - lx, iy0 - ly))
        return out.convert("RGB")

    def _draw_onto(self, img, s, region, fast=False):
        t = s["type"]
        if t == "blur":
            return
        if t in ("pen", "line", "arrow"):
            self._path_aa(img, s, region, fast)
        elif t in ("rect", "ellipse"):
            self._shape_aa(img, s, region, fast)
        elif t == "text":
            font = _get_font(s.get("size", 24))
            ImageDraw.Draw(img).text(
                (s["x"] - region[0], s["y"] - region[1]), s["text"],
                font=font, fill=s["color"],
            )

    def _path_aa(self, img, s, region, fast=False):
        pts = s["points"]
        if len(pts) < 2:
            return
        width = s["width"]
        arrow = s["type"] == "arrow"
        head_len = max(width * 4, 14) if arrow else 0
        m = int(width) + int(head_len) + 12
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        x0, y0 = int(min(xs)) - m, int(min(ys)) - m
        x1, y1 = int(max(xs)) + m, int(max(ys)) + m
        ix0, iy0 = max(x0, region[0]), max(y0, region[1])
        ix1, iy1 = min(x1, region[2]), min(y1, region[3])
        if ix1 <= ix0 or iy1 <= iy0:
            return
        bw, bh = ix1 - ix0, iy1 - iy0
        sc = 1 if fast else 2
        layer = Image.new("RGBA", (bw * sc, bh * sc), (0, 0, 0, 0))
        d = ImageDraw.Draw(layer)
        p2 = [((x - ix0) * sc, (y - iy0) * sc) for x, y in pts]
        w2 = width * sc
        if arrow:
            d.polygon(self._arrow_head(p2[-2], p2[-1], w2), fill=s["color"])
        d.line(p2, fill=s["color"], width=w2, joint="curve")
        r2 = w2 / 2
        for px, py in (p2[0], p2[-1]):
            d.ellipse((px - r2, py - r2, px + r2, py + r2), fill=s["color"])
        if sc == 2:
            layer = layer.resize((bw, bh), Image.BILINEAR)
        img.alpha_composite(layer, (ix0 - region[0], iy0 - region[1]))

    def _shape_aa(self, img, s, region, fast=False):
        p0, p1 = s["points"]
        w = s["width"]
        hw = w / 2
        lx, ly = int(min(p0[0], p1[0]) - hw), int(min(p0[1], p1[1]) - hw)
        rx, ry = int(max(p0[0], p1[0]) + hw), int(max(p0[1], p1[1]) + hw)
        m = int(w) + 12
        x0, y0 = lx - m, ly - m
        x1, y1 = rx + m, ry + m
        ix0, iy0 = max(x0, region[0]), max(y0, region[1])
        ix1, iy1 = min(x1, region[2]), min(y1, region[3])
        if ix1 <= ix0 or iy1 <= iy0:
            return
        bw, bh = ix1 - ix0, iy1 - iy0
        sc = 1 if fast else 2
        layer = Image.new("RGBA", (bw * sc, bh * sc), (0, 0, 0, 0))
        d = ImageDraw.Draw(layer)
        box = ((lx - ix0) * sc, (ly - iy0) * sc, (rx - ix0) * sc, (ry - iy0) * sc)
        if s["type"] == "rect":
            d.rectangle(box, outline=s["color"], width=w * sc)
        else:
            d.ellipse(box, outline=s["color"], width=w * sc)
        if sc == 2:
            layer = layer.resize((bw, bh), Image.BILINEAR)
        img.alpha_composite(layer, (ix0 - region[0], iy0 - region[1]))

    def _crop_rendered(self, box, fast=False):
        if not self._strokes:
            return self._image.crop(box).convert("RGB")
        if fast:
            return self._render_box_fast(box)
        return self._render_box(box)

    def _crop_for_ocr(self, box):
        """
        Изображение для OCR: исходный кадр с применённой замазкой (блюром),
        чтобы замазанные области не распознавались.
        """
        base = self._image.crop(box).convert("RGB")

        for s in self._strokes:
            if s["type"] == "blur":
                base = self._blur_onto(base, s, box)

        return base

    def _blur_mask(self, pts, width, radius, size):
        """
        Маска блюр-штриха: трасса линии со скруглёнными концами.
        Мягкие края (GaussianBlur маски), чтобы блюр не выглядел «наклейкой».
        """
        w, h = size
        mask = Image.new("L", (w, h), 0)
        d = ImageDraw.Draw(mask)
        d.line(pts, fill=255, width=width, joint="curve")
        r = width / 2
        for px, py in (pts[0], pts[-1]):
            d.ellipse((px - r, py - r, px + r, py + r), fill=255)
        if radius > 2:
            mask = mask.filter(ImageFilter.GaussianBlur(max(2.0, radius * 0.35)))
            ext = mask.getextrema()
            mmax = ext[1]
            if mmax > 0:
                factor = 255.0 / mmax
                mask = mask.point(lambda i: min(255, int(i * factor)))
        return mask

    def _blur_image(self, img, radius):
        """
        Мощное размытие, но с даунскейлом для больших областей.
        Для blur/замазывания текста это обычно нормально:
        итог всё равно сильно размыт, зато работает заметно быстрее.
        """
        w, h = img.size
        if w <= 0 or h <= 0:
            return img

        max_side = 900
        scale = min(1.0, max_side / max(w, h))

        if scale < 1.0:
            small = img.resize(
                (max(1, int(w * scale)), max(1, int(h * scale))),
                Image.BILINEAR,
            )

            r1 = max(2, int(radius * scale * 0.8))
            r2 = max(1, int(radius * scale * 0.3))

            small = small.filter(ImageFilter.BoxBlur(r1))
            small = small.filter(ImageFilter.GaussianBlur(r2))

            return small.resize((w, h), Image.BILINEAR)

        r = max(4, int(radius * 0.8))
        b1 = img.filter(ImageFilter.BoxBlur(r))
        return b1.filter(ImageFilter.GaussianBlur(max(2, int(r * 0.4))))

    def _blur_onto(self, img, s, region):
        """
        Размывает изображение img в пределах штриха.
        Для blur теперь поддерживается прямоугольная область:
        s["shape"] == "rect", s["points"] = [(x0, y0), (x1, y1)].
        """
        lx, ly, rx, ry = region
        w, h = rx - lx, ry - ly

        if w <= 0 or h <= 0:
            return img

        radius = max(1, s.get("blur_radius", 12))

        # Новая прямоугольная замазка.
        if s.get("shape") == "rect" and len(s.get("points", [])) >= 2:
            p0, p1 = s["points"][:2]

            x0 = int(min(max(min(p0[0], p1[0]) - lx, 0), w))
            y0 = int(min(max(min(p0[1], p1[1]) - ly, 0), h))
            x1 = int(min(max(max(p0[0], p1[0]) - lx, 0), w))
            y1 = int(min(max(max(p0[1], p1[1]) - ly, 0), h))

            if x1 <= x0 or y1 <= y0:
                return img

            crop = img.crop((x0, y0, x1, y1))
            blurred = self._blur_image(crop, radius)

            img.paste(blurred, (x0, y0))
            return img

        # Старый свободный blur-штрих оставлен для совместимости.
        if len(s.get("points", [])) < 2:
            return img

        width = s.get("width", 16)
        margin = int(width + radius + 8)

        xs = []
        ys = []

        for x, y in s["points"]:
            xs.append(min(max(x - lx, 0), w))
            ys.append(min(max(y - ly, 0), h))

        x0 = max(0, int(min(xs)) - margin)
        y0 = max(0, int(min(ys)) - margin)
        x1 = min(w, int(max(xs)) + margin)
        y1 = min(h, int(max(ys)) + margin)

        if x1 <= x0 or y1 <= y0:
            return img

        crop = img.crop((x0, y0, x1, y1))
        cw, ch = crop.size

        pts = []
        for x, y in s["points"]:
            px = min(max(x - lx, 0), w) - x0
            py = min(max(y - ly, 0), h) - y0
            pts.append((min(max(px, 0), cw), min(max(py, 0), ch)))

        mask = self._blur_mask(pts, width, radius, (cw, ch))
        blurred = self._blur_image(crop, radius)

        img.paste(Image.composite(blurred, crop, mask), (x0, y0))
        return img
