import time
import tkinter as tk
import logger as L
from .constants import TOOLBAR_ICONS, ICON_SIZE, ICON_GAP, ICON_FONT, PALETTE, WIDTHS


class ToolbarMixin:
    def _ensure_toolbar(self):
        if self._tb_ready:
            return
        self._tb_ready = True
        for action, glyph in TOOLBAR_ICONS:
            body = self.canvas.create_rectangle(
                0, 0, ICON_SIZE, ICON_SIZE, fill="#2b2b2b", outline="#555555", width=1,
            )
            txt = self.canvas.create_text(
                ICON_SIZE / 2, ICON_SIZE / 2, text=glyph, fill="#ffffff", font=ICON_FONT,
            )
            self._tb_icons.append({"action": action, "body": body, "text": txt, "rect": None})

    def _position_toolbar(self):
        if not self._tb_ready or self._selected is None:
            return
        lx, ly, rx, ry = self._selected
        n = len(self._tb_icons)
        w = ICON_SIZE
        h = n * (ICON_SIZE + ICON_GAP) - ICON_GAP
        if rx + 14 + w <= self._vw:
            x = rx + 14
            self._tb_side = "right"
        else:
            x = lx - 14 - w
            self._tb_side = "left"
        x = min(max(x, 8), self._vw - w - 8)
        y = ly
        if y + h > self._vh - 8:
            y = max(self._vh - 8 - h, 8)
        for i, icon in enumerate(self._tb_icons):
            by = y + i * (ICON_SIZE + ICON_GAP)
            self.canvas.coords(icon["body"], x, by, x + ICON_SIZE, by + ICON_SIZE)
            self.canvas.coords(icon["text"], x + ICON_SIZE / 2, by + ICON_SIZE / 2)
            icon["rect"] = (x, by, x + ICON_SIZE, by + ICON_SIZE)
        self._refresh_toolbar_fill()

    def _refresh_toolbar_fill(self):
        active_action = f"tool:{self._tool}" if self._tool else "select"
        ocr_busy = getattr(self, "_ocr_busy", False)

        for icon in self._tb_icons:
            action = icon["action"]

            if action == "ocr" and ocr_busy:
                self.canvas.itemconfigure(
                    icon["body"],
                    fill="#3a3a3a",
                    outline="#0a84ff",
                )

                try:
                    self.canvas.itemconfigure(icon["text"], text="…")
                except tk.TclError:
                    pass

                continue

            if action == active_action:
                self.canvas.itemconfigure(
                    icon["body"],
                    fill="#3a3a3a",
                    outline="#00d4aa",
                )

            elif action == "palette":
                self.canvas.itemconfigure(
                    icon["body"],
                    fill=self._color,
                    outline="#555555",
                )

            else:
                self.canvas.itemconfigure(
                    icon["body"],
                    fill="#2b2b2b",
                    outline="#555555",
                )

            if action == "ocr":
                try:
                    self.canvas.itemconfigure(icon["text"], text="🔎")
                except tk.TclError:
                    pass

    def _hit_floating(self, x, y):
        if self._selected is None:
            return None
        for rect, act in self._palette_rects:
            if self._point_in_rect(x, y, rect):
                return act
        for rect, act in self._width_rects:
            if self._point_in_rect(x, y, rect):
                return act
        for icon in self._tb_icons:
            if icon["rect"] is None:
                continue
            if self._point_in_rect(x, y, icon["rect"]):
                return (icon["action"],)
        return None

    def _handle_floating(self, hit):
        action = hit[0]
        if action == "select":
            self._pick_tool(None)
        elif action == "undo":
            self._undo_stroke()
        elif action == "ocr":
            self._run_ocr()
        elif action == "palette":
            if self._panel_guard("palette"):
                self._toggle_palette()
        elif action == "width":
            if self._panel_guard("width"):
                self._toggle_width()
        elif action == "camera":
            self._make_shot()
        elif action == "color":
            self._color = hit[1]
            self._hide_panel("palette")
            self._refresh_toolbar_fill()
        elif action == "wopt":
            self._width_v = hit[1]
            self._hide_panel("width")
            self._refresh_toolbar_fill()
        elif action.startswith("tool:"):
            self._pick_tool(action.split(":", 1)[1])

    def _panel_guard(self, kind):
        now = time.monotonic()
        if now - self._last_panel < 0.45 and self._last_panel_act == kind:
            return False
        self._last_panel = now
        self._last_panel_act = kind
        return True

    def _pick_tool(self, tool):
        self._flush_text_entry(force=True)

        self._tool = tool

        if tool is not None:
            self._clear_stroke_selection()

        if tool == "blur":
            self._width_v = max(16, self._width_v)
        self._hide_panel("all")
        self._refresh_toolbar_fill()
        if self._tool:
            L.info(f"Выбран инструмент: {self._tool}")
        else:
            L.info("Инструмент выключен (режим выделения)")

    def _toggle_palette(self):
        if self._palette_rects:
            self._hide_panel("palette")
        else:
            self._hide_panel("width")
            self._build_palette()

    def _toggle_width(self):
        if self._width_rects:
            self._hide_panel("width")
        else:
            self._hide_panel("palette")
            self._build_width()

    def _toolbar_anchor(self, action):
        for icon in self._tb_icons:
            if icon["action"] == action and icon["rect"] is not None:
                return icon["rect"]
        return None

    def _build_palette(self):
        rect = self._toolbar_anchor("palette")
        if rect is None:
            return
        x0, y0 = rect[0], rect[1]
        sw, step = 22, 26
        ids, rects = [], []
        for i, color in enumerate(PALETTE):
            if self._tb_side == "right":
                bx = x0 - sw - i * step
            else:
                bx = x0 + sw + i * step
            bx = max(bx, 4)
            item = self.canvas.create_rectangle(
                bx, y0, bx + sw, y0 + sw,
                fill=color,
                outline="#ffffff" if color == self._color else "#555555",
            )
            ids.append(item)
            rects.append(((bx, y0, bx + sw, y0 + sw), ("color", color)))
        self._palette_ids = ids
        self._palette_rects = rects

    def _build_width(self):
        rect = self._toolbar_anchor("width")
        if rect is None:
            return
        x0, y0 = rect[0], rect[1]
        sw, step = 26, 30
        ids, rects = [], []
        for i, w in enumerate(WIDTHS):
            if self._tb_side == "right":
                bx = x0 - sw - i * step
            else:
                bx = x0 + sw + i * step
            bx = max(bx, 4)
            cy = y0 + 12
            item = self.canvas.create_oval(
                bx + 3, cy - 2, bx + sw - 3, cy + 2 + w,
                fill="#ffffff", outline="#ffffff",
            )
            ids.append(item)
            rects.append(((bx, y0, bx + sw, y0 + 26), ("wopt", w)))
        self._width_ids = ids
        self._width_rects = rects

    def _hide_panel(self, kind):
        if kind in ("all", "palette") and self._palette_ids:
            for item in self._palette_ids:
                self.canvas.delete(item)
            self._palette_ids = []
            self._palette_rects = []
        if kind in ("all", "width") and self._width_ids:
            for item in self._width_ids:
                self.canvas.delete(item)
            self._width_ids = []
            self._width_rects = []
