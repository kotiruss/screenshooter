import tkinter as tk
from types import SimpleNamespace

from PIL import Image, ImageTk

from .constants import FRAME_COLOR, ZOOM_CROP, ZOOM_SIZE


class ZoomMixin:
    def _show_zoom(self, event):
        if self._zoom_photo is None:
            self._make_zoom_panel()
        gx = event.x_root
        gy = event.y_root
        cx = min(max(gx - self.winfo_rootx(), 0), self._vw)
        cy = min(max(gy - self.winfo_rooty(), 0), self._vh)

        if getattr(self, "_mode", None) == "resize" and getattr(self, "_selected", None) is not None and getattr(self, "_anchor", None) is not None:
            lx, ly, rx, ry = self._selected
            anchor = self._anchor
            if "w" in anchor:
                cx = lx
            elif "e" in anchor:
                cx = rx
            else:
                cx = min(max(cx, lx), rx)

            if "n" in anchor:
                cy = ly
            elif "s" in anchor:
                cy = ry
            else:
                cy = min(max(cy, ly), ry)

        half = ZOOM_CROP // 2
        fx = min(max(cx - half, 0), self._vw - ZOOM_CROP)
        fy = min(max(cy - half, 0), self._vh - ZOOM_CROP)
        self._zoom_photo = ImageTk.PhotoImage(
            self._crop_rendered((fx, fy, fx + ZOOM_CROP, fy + ZOOM_CROP)).resize(
                (ZOOM_SIZE, ZOOM_SIZE), Image.NEAREST
            )
        )
        self._zoom_canvas.itemconfigure(self._zoom_item, image=self._zoom_photo)
        px = (cx - fx) * ZOOM_SIZE // ZOOM_CROP
        py = (cy - fy) * ZOOM_SIZE // ZOOM_CROP
        self._zoom_canvas.coords(self._zoom_cross_v, px, 0, px, ZOOM_SIZE)
        self._zoom_canvas.coords(self._zoom_cross_h, 0, py, ZOOM_SIZE, py)
        place = self._zoom_place(cx, cy)
        if place is None:
            x, y = self._idle_zoom_place(gx, gy)
        else:
            x, y = place
        self._zoom.geometry(f"+{x}+{y}")
        self._zoom.deiconify()
        self._zoom.attributes("-topmost", True)
        self._zoom.lift()

    def _idle_zoom_place(self, gx, gy):
        """Позиция зума в режиме ожидания: сбоку от курсора (не перекрывая его)."""
        zs = ZOOM_SIZE
        off = 28
        x = gx + off
        y = gy + off
        if x + zs > self._vx + self._vw:
            x = gx - zs - off
        if y + zs > self._vy + self._vh:
            y = gy - zs - off
        return (
            min(max(x, self._vx + 8), self._vx + self._vw - zs - 8),
            min(max(y, self._vy + 8), self._vy + self._vh - zs - 8),
        )

    def _show_zoom_at_pointer(self):
        """Показывает зум под курсором сразу после открытия оверлея."""
        try:
            px, py = self.winfo_pointerxy()
        except tk.TclError:
            return
        self._show_zoom(SimpleNamespace(x_root=px, y_root=py))

    def _zoom_place(self, cx, cy):
        rect = None
        if self._selected is not None and self._mode in ("move", "resize"):
            rect = self._selected
        elif self._mode == "draw" and self._down is not None:
            rect = (min(self._down[0], cx), min(self._down[1], cy),
                    max(self._down[0], cx), max(self._down[1], cy))
        if rect is None:
            return None
        lx, ly, rx, ry = rect
        zs = ZOOM_SIZE
        m = 12
        places = []
        if rx + m + zs <= self._vw:
            places.append((rx + m, min(max(cy - zs // 2, m), self._vh - zs - m)))
        if ry + m + zs <= self._vh:
            places.append((min(max(cx - zs // 2, m), self._vw - zs - m), ry + m))
        if ly - m - zs >= 0:
            places.append((min(max(cx - zs // 2, m), self._vw - zs - m), ly - m - zs))
        if lx - m - zs >= 0:
            places.append((lx - m - zs, min(max(cy - zs // 2, m), self._vh - zs - m)))
        if not places and lx + 2 * m + zs <= rx and ly + 2 * m + zs <= ry:
            places.extend([
                (lx + m, ly + m),
                (rx - m - zs, ly + m),
                (lx + m, ry - m - zs),
                (rx - m - zs, ry - m - zs),
            ])
        if not places:
            return None
        bx, by = min(places, key=lambda p: (p[0] + zs / 2 - cx) ** 2 + (p[1] + zs / 2 - cy) ** 2)
        return self._vx + bx, self._vy + by

    def _make_zoom_panel(self):
        self._zoom = tk.Toplevel(self)
        self._zoom.overrideredirect(True)
        self._zoom.configure(bg="#111111")
        self._zoom_canvas = tk.Canvas(
            self._zoom, width=ZOOM_SIZE, height=ZOOM_SIZE, bg="#111111",
            highlightthickness=1, highlightbackground="#ffffff",
        )
        self._zoom_canvas.pack()
        self._zoom_photo = ImageTk.PhotoImage(
            self._image.crop((0, 0, ZOOM_CROP, ZOOM_CROP)).resize(
                (ZOOM_SIZE, ZOOM_SIZE), Image.NEAREST
            )
        )
        self._zoom_item = self._zoom_canvas.create_image(0, 0, anchor="nw", image=self._zoom_photo)
        self._zoom_cross_v = self._zoom_canvas.create_line(
            0, 0, 0, ZOOM_SIZE, fill=FRAME_COLOR, width=1, dash=(2, 2)
        )
        self._zoom_cross_h = self._zoom_canvas.create_line(
            0, 0, ZOOM_SIZE, 0, fill=FRAME_COLOR, width=1, dash=(2, 2)
        )
        self._zoom.withdraw()

    def _hide_zoom(self):
        if getattr(self, "_zoom", None) is not None:
            self._zoom.withdraw()
