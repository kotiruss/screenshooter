import tkinter as tk

from PIL import ImageEnhance, ImageTk

from src.core import logger as L
from src.core.capture import virtual_screen
from src.core.settings import load_tool_widths

from .constants import (
    FRAME_COLOR,
    HANDLE,
    INFO_COLOR,
    MIN_SIZE,
)
from .geometry import GeometryMixin
from .ocr_action import OCRActionMixin
from .rendering import RenderingMixin
from .toolbar import ToolbarMixin
from .tools import ToolsMixin
from .win32_taskbar import (
    HWND_TOPMOST,
    SWP_NOACTIVATE,
    SWP_NOMOVE,
    SWP_NOSIZE,
    _user32,
    hide_taskbars,
    restore_taskbars,
)
from .zoom import ZoomMixin


class RegionSelector(
    tk.Toplevel,
    GeometryMixin,
    RenderingMixin,
    ZoomMixin,
    ToolbarMixin,
    ToolsMixin,
    OCRActionMixin,
):
    def __init__(self, master, image, on_done):
        super().__init__(master)
        self._image = image
        self._on_done = on_done
        self.closed = False
        self._close_reason = ""
        self._down = None
        self._cur = None
        self._bright_photo = None
        self._bright_rgb = None
        self._bright_box = None
        self._bright_base = None
        self._zoom_photo = None
        self._selected = None
        self._mode = None
        self._anchor = None
        self._sel0 = None
        self._draw_item = None
        self._handles = {}
        self._handle_map = {}
        self._last_box = None

        self._tool = None
        self._color = "#ff3b30"
        self._tool_widths = load_tool_widths()
        self._last_draw_tool = None
        self._width_v = self._tool_widths["pen"]
        self._strokes = []
        self._stroke = None
        self._text_entry = None
        self._text_edit_stroke = None
        self._move_stroke = None
        self._move_ghost = []
        self._move_sel0 = None
        self._stroke_selected = None
        self._stroke_sel_frame = None
        self._stroke_handle_items = []
        self._stroke_handle_map = {}
        self._stroke_edit_btn = None
        self._stroke_edit_btn_text = None
        self._stroke_resize_handle = None
        self._stroke_edit_orig = None
        self._last_panel = 0.0
        self._last_panel_act = None
        self._refresh_after = None
        self._cache_box = None

        self._tb_icons = []
        self._tb_ready = False
        self._tb_side = "right"
        self._palette_ids = []
        self._palette_rects = []
        self._width_ids = []
        self._width_rects = []

        self._base_rgba = image.convert("RGBA")
        self._vx, self._vy, self._vw, self._vh = virtual_screen()

        self._scale = 1.0
        if self._vw > 0 and image.size[0] != self._vw:
            self._scale = image.size[0] / float(self._vw)
            L.warning(
                f"Размер захвата {image.size[0]}x{image.size[1]} != размер окна "
                f"{self._vw}x{self._vh}: применяется коррекционный масштаб {self._scale:.4f}"
            )

        self._trays = hide_taskbars()
        if self._trays:
            L.info(f"Скрыты панели задач на время выделения: {len(self._trays)}")
        L.info(f"Оверлей выделения открыт: {self._vw}x{self._vh} на ({self._vx}, {self._vy})")
        L.info(
            f"Захват {image.size[0]}x{image.size[1]}, "
            f"окно {self._vw}x{self._vh}, масштаб {self._scale:.4f}"
        )

        self.overrideredirect(True)
        self.attributes("-topmost", True)
        self.configure(bg="black")
        self.geometry(f"{self._vw}x{self._vh}+{self._vx}+{self._vy}")

        dimmed = ImageEnhance.Brightness(image).enhance(0.35)
        self._base_photo = ImageTk.PhotoImage(dimmed)

        self.canvas = tk.Canvas(
            self, width=self._vw, height=self._vh, bg="black",
            highlightthickness=0, cursor="crosshair",
        )
        self.canvas.pack()
        self._base_item = self.canvas.create_image(0, 0, anchor="nw", image=self._base_photo)
        self._sel_frame = None
        self._bright_item = None
        self._info = self.canvas.create_text(
            16, 12, anchor="nw", fill=INFO_COLOR,
            font=("Segoe UI", 13, "bold"), text="",
        )
        self._hint_default = (
            "Панель у рамки: ✏ рисовать, ◐ блюр — растянуть прямоугольник, 🎨 цвет, ▬ толщина, 🔎 распознать текст, 📷 — сохранить. "
            "ПКМ по элементу — взять в фокус (ЛКМ: двигать, ручки, Del — удалить). Двигать/тянуть рамку — курсор ✛. "
            "ESC — отмена, Ctrl+Z — отменить штрих, Ctrl+Enter — перенос строки в тексте"
        )
        self._hint = self.canvas.create_text(
            16, self._vh - 14, anchor="sw", fill="#dddddd",
            font=("Segoe UI", 11), text=self._hint_default,
        )

        self.canvas.bind("<ButtonPress-1>", self._on_press)
        self.canvas.bind("<B1-Motion>", self._on_drag)
        self.canvas.bind("<ButtonRelease-1>", self._on_release)
        self.canvas.bind("<Double-Button-1>", self._on_double)
        self.canvas.bind("<ButtonPress-3>", self._on_press_edit)
        self.canvas.bind("<B3-Motion>", self._on_drag)
        self.canvas.bind("<ButtonRelease-3>", self._on_release)
        self.canvas.bind("<Motion>", self._on_motion)
        self.canvas.bind("<Leave>", self._on_leave)
        self.bind("<Escape>", self._cancel)
        self.bind("<Return>", lambda e: self._confirm(e) or "break")
        self.bind("<Delete>", lambda e: self._delete_selected_stroke(e) or "break")
        self.bind("<Control-z>", lambda e: self._undo_stroke() or "break")
        self.bind("<Map>", lambda e: self._force_topmost())
        self.bind("<FocusOut>", lambda e: self._force_topmost())

        self.update_idletasks()
        self._force_topmost()
        self.focus_force()
        try:
            self.grab_set_global()
        except tk.TclError:
            try:
                self.grab_set()
            except tk.TclError:
                pass
        self.after(60, self._force_topmost)
        self._keep_loop()
        self._show_zoom_at_pointer()

    def _force_topmost(self):
        # Если открыто окно OCR, не нужно принудительно поднимать редактор выше него.
        ocr_win = getattr(self, "_ocr_window", None)

        if ocr_win is not None:
            try:
                if ocr_win.winfo_exists():
                    return
            except tk.TclError:
                pass

        try:
            _user32.SetWindowPos(
                self.winfo_id(), HWND_TOPMOST, 0, 0, 0, 0,
                SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE,
            )
        except Exception:
            pass

    def _keep_loop(self):
        self._force_topmost()
        if not self.closed and self.winfo_exists():
            self.after(600, self._keep_loop)

    def _on_leave(self, _event=None):
        zoom = getattr(self, "_zoom", None)
        if zoom is not None:
            try:
                px, py = self.winfo_pointerxy()
                if zoom.winfo_containing(px, py) is zoom:
                    return
            except tk.TclError:
                pass
        self._hide_zoom()

    def _on_motion(self, event):
        if self._stroke is not None or self._down is not None or self._mode is not None:
            return
        if getattr(self, "_text_entry", None) is not None:
            return
        if self._hit_floating(event.x, event.y) is not None:
            self._hide_zoom()
            return
        self._show_zoom(event)

    def _on_press(self, event):
        self._cur = (event.x, event.y)
        self._flush_text_entry(force=True)

        hit = self._hit_floating(event.x, event.y)
        if hit is not None:
            self._handle_floating(hit)
            return

        item = self._canvas_item_at()

        if item is not None and item in self._handles:
            self._start_resize(event, self._handles[item])
            return

        # Ручки редактирования конкретного элемента
        if item is not None and item in getattr(self, "_stroke_handle_map", {}):
            self._start_stroke_resize(event, self._stroke_handle_map[item])
            return

        if item is not None and item in (
            getattr(self, "_stroke_edit_btn", None),
            getattr(self, "_stroke_edit_btn_text", None),
        ):
            s = getattr(self, "_stroke_selected", None)
            if s is not None and s in self._strokes:
                self._edit_text_stroke(s)
            return

        sel = getattr(self, "_stroke_selected", None)

        # Перемещение уже сфокусированного элемента — ЛКМ (в режиме выделения).
        if (
            self._tool is None
            and sel is not None
            and sel in self._strokes
            and self._stroke_hit(sel, event.x, event.y)
        ):
            self._start_move_stroke(event, sel)
            return

        if self._tool is None:
            ms = self._hit_stroke(event.x, event.y, allow_blur=False)
            if ms is not None:
                self._select_stroke(ms)
                self._start_move_stroke(event, ms)
                return

            self._clear_stroke_selection()

        if self._tool is not None:
            self._start_stroke(event)
        elif item is not None and item != self._base_item and self._selected:
            self._start_move(event)
        else:
            self._start_draw(event)

    def _canvas_item_at(self):
        items = self.canvas.find_withtag("current")
        return items[0] if items else None

    def _on_press_edit(self, event):
        self._flush_text_entry(force=True)

        if self._hit_floating(event.x, event.y) is not None:
            return

        ms = self._hit_stroke(event.x, event.y)
        if ms is not None:
            self._select_stroke(ms)
            self._start_move_stroke(event, ms)
            return

        s = getattr(self, "_stroke_selected", None)
        if s is not None and s in self._strokes:
            self._start_move_stroke(event, s)

    def _on_drag(self, event):
        if self._stroke is not None:
            self._update_stroke(event)
            return

        if self._mode == "sresize":
            self._update_stroke_resize(event)
            return

        if self._mode == "mstroke":
            x, y = event.x, event.y
            dx, dy = x - self._move_px, y - self._move_py
            self._move_px, self._move_py = x, y

            for _, item in self._move_ghost:
                self.canvas.move(item, dx, dy)

            return

        if self._down is None:
            return
        x, y = event.x, event.y
        self._cur = (x, y)
        if self._mode == "draw":
            x0, y0 = self._down
            self.canvas.coords(self._draw_item, x0, y0, x, y)
            self._update_info(x0, y0, x, y)
        elif self._mode == "move":
            lx, ly, rx, ry = self._sel0
            w, h = rx - lx, ry - ly
            nlx = self._clamp(lx + x - self._down[0], 0, self._vw - w)
            nly = self._clamp(ly + y - self._down[1], 0, self._vh - h)
            self._selected = (nlx, nly, nlx + w, nly + h)
            self._update_rect()
        elif self._mode == "resize":
            lx, ly, rx, ry = self._sel0
            nl, nt, nr, nb = lx, ly, rx, ry
            if "e" in self._anchor:
                nr = self._clamp(x, lx + MIN_SIZE, self._vw)
            if "w" in self._anchor:
                nl = self._clamp(x, 0, rx - MIN_SIZE)
            if "s" in self._anchor:
                nb = self._clamp(y, ly + MIN_SIZE, self._vh)
            if "n" in self._anchor:
                nt = self._clamp(y, 0, ry - MIN_SIZE)
            self._selected = (nl, nt, nr, nb)
            self._update_rect()
        self._show_zoom(event)

    def _update_rect(self):
        lx, ly, rx, ry = self._selected
        self.canvas.coords(self._sel_frame, lx, ly, rx, ry)
        self._update_info(lx, ly, rx, ry)
        self._position_toolbar()
        self._update_inner(lx, ly, rx, ry)

    def _update_inner(self, lx, ly, rx, ry):
        if self._bright_item is None:
            return
        box = (lx, ly, rx, ry)
        if box != self._last_box:
            self._bright_rgb = self._crop_rendered(box, fast=True)
            self._bright_photo = ImageTk.PhotoImage(self._bright_rgb)
            self.canvas.itemconfigure(self._bright_item, image=self._bright_photo)
            self._last_box = box
            self._bright_box = box
            self._bright_base = self._image.crop(box).convert("RGB")
        self.canvas.coords(self._bright_item, lx, ly)
        self._place_handles(lx, ly, rx, ry)

    def _on_release(self, event):
        if self._stroke is not None:
            self._commit_stroke()
            self._hide_zoom()
            return

        if self._mode == "mstroke":
            self._commit_move_stroke()
            self._mode = None
            return

        if self._mode == "sresize":
            self._commit_stroke_resize()
            self._mode = None
            return

        if self._down is None:
            return

        x0, y0 = self._down
        self._down = None
        self._hide_zoom()

        if self._mode == "draw":
            lx, ly = min(x0, event.x), min(y0, event.y)
            rx, ry = max(x0, event.x), max(y0, event.y)

            self.canvas.delete(self._draw_item)
            self._draw_item = None

            if rx - lx < MIN_SIZE or ry - ly < MIN_SIZE:
                self._cancel(None)
                return

            self._selected = (lx, ly, rx, ry)
            self._finalize_selection()

        self._mode = None

    def _finalize_selection(self):
        lx, ly, rx, ry = self._selected
        self._clear_selection_visuals()
        self._sel_frame = self.canvas.create_rectangle(
            lx, ly, rx, ry, outline=FRAME_COLOR, width=2
        )
        self._bright_rgb = self._crop_rendered((lx, ly, rx, ry), fast=True)
        self._bright_photo = ImageTk.PhotoImage(self._bright_rgb)
        self._bright_item = self.canvas.create_image(lx, ly, anchor="nw", image=self._bright_photo)
        self._last_box = (lx, ly, rx, ry)
        self._bright_box = self._last_box
        self._bright_base = self._image.crop((lx, ly, rx, ry)).convert("RGB")
        self._redraw_handles()
        self._ensure_toolbar()
        self._position_toolbar()
        self._update_info(lx, ly, rx, ry)

    def _clear_selection_visuals(self):
        if self._sel_frame is not None:
            self.canvas.delete(self._sel_frame)
            self._sel_frame = None
        if self._bright_item is not None:
            self.canvas.delete(self._bright_item)
            self._bright_item = None
        for item in self._handles:
            self.canvas.delete(item)
        self._handles.clear()
        self._handle_map.clear()
        self._last_box = None
        self._bright_rgb = None
        self._bright_box = None
        self._bright_base = None
        self._hide_panel("all")

    def _redraw_handles(self):
        for item in self._handles:
            self.canvas.delete(item)
        self._handles.clear()
        self._handle_map.clear()
        lx, ly, rx, ry = self._selected
        cx, cy = (lx + rx) / 2, (ly + ry) / 2
        k = HANDLE // 2
        handles = [
            (lx, ly, "nw"),
            (cx, ly, "n"),
            (rx, ly, "ne"),
            (rx, cy, "e"),
            (rx, ry, "se"),
            (cx, ry, "s"),
            (lx, ry, "sw"),
            (lx, cy, "w"),
        ]
        for hx, hy, anchor in handles:
            item = self.canvas.create_rectangle(
                hx - k, hy - k, hx + k, hy + k,
                fill=FRAME_COLOR, outline="#ffffff", width=1,
            )
            self._handles[item] = anchor
            self._handle_map[anchor] = item

    def _place_handles(self, lx, ly, rx, ry):
        if not self._handle_map:
            return
        cx, cy = (lx + rx) / 2, (ly + ry) / 2
        k = HANDLE // 2
        for anchor, (hx, hy) in {
            "nw": (lx, ly),
            "n": (cx, ly),
            "ne": (rx, ly),
            "e": (rx, cy),
            "se": (rx, ry),
            "s": (cx, ry),
            "sw": (lx, ry),
            "w": (lx, cy),
        }.items():
            item = self._handle_map.get(anchor)
            if item is not None:
                self.canvas.coords(item, hx - k, hy - k, hx + k, hy + k)

    def _on_double(self, event):
        s = self._hit_stroke(event.x, event.y)
        if s is not None and s.get("type") == "text":
            self._edit_text_stroke(s)
            return
        if not self._selected:
            return
        if self._point_in_rect(event.x, event.y, self._selected):
            self._confirm()

    def _confirm(self, event=None):
        if self._tool is not None:
            return
        self._make_shot()

    def _make_shot(self):
        if not self._selected:
            return
        lx, ly, rx, ry = self._selected
        w, h = rx - lx, ry - ly
        s = self._scale
        sx = int(round(lx * s))
        sy = int(round(ly * s))
        sw = max(1, int(round(w * s)))
        sh = max(1, int(round(h * s)))
        L.info(
            f"Выделение: сырые координаты ({lx}, {ly})-({rx}, {ry}) = {w}x{h} лог. ед., "
            f"scale={s:.4f} → кроп ({sx}, {sy}) {sw}x{sh} пикс."
        )
        self._done((sx, sy, sw, sh))

    def _update_info(self, x0, y0, x1, y1):
        w, h = abs(x1 - x0), abs(y1 - y0)
        lx, ly = min(x0, x1), min(y0, y1)
        s = self._scale
        sw, sh = int(round(w * s)), int(round(h * s))
        px, py = int(round((lx + self._vx) * s)), int(round((ly + self._vy) * s))
        self.canvas.itemconfigure(self._info, text=f"{sw} × {sh}    ({px}, {py})")

    def _cancel(self, _event=None):
        L.info("Выделение отменено пользователем (ESC / правая кнопка)")
        self._hide_zoom()
        self._done(None)

    def _done(self, region, reason=""):
        if self.closed:
            return
        self.closed = True
        self._close_reason = reason

        if getattr(self, "_ocr_window", None) is not None:
            try:
                self._ocr_window.close()
            except Exception:
                pass

        restore_taskbars(self._trays)
        if self._trays:
            L.info("Панели задач восстановлены")
        try:
            self.grab_release()
        except tk.TclError as exc:
            L.warning(f"Не удалось снять глобальный захват ввода: {exc!r}")
        final_image = None
        if region:
            lx, ly, w, h = region
            try:
                final_image = self._crop_rendered((lx, ly, lx + w, ly + h))
                L.info(
                    f"Итоговый снимок сформирован: {final_image.size[0]}x{final_image.size[1]} "
                    f"(кроп {lx},{ly} {w}x{h})"
                )
            except Exception as exc:
                L.exception(f"Не удалось сформировать итоговый снимок: {exc!r}")
        self.destroy()
        self._on_done(region, final_image)
