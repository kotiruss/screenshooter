import copy
import math
import time
import tkinter as tk
from tkinter import font as tkfont

from PIL import Image, ImageDraw, ImageFilter, ImageTk

from src.core import logger as L

from .constants import FRAME_COLOR, HANDLE, MIN_SIZE, TEXT_FONT, TEXT_SIZE


def _text_widget_width(text):
    try:
        f = tkfont.Font(font=TEXT_FONT)
    except tk.TclError:
        return len(text) + 2
    lines = text.split("\n") if text else [""]
    px = max(f.measure(line) for line in lines)
    unit = max(1, f.measure("0"))
    return min(max(int(math.ceil(px / unit)) + 2, 2), 300)


class ToolsMixin:
    def _start_draw(self, event):
        self._clear_stroke_selection()

        self._selected = None
        self._mode = "draw"
        self._down = (event.x, event.y)
        self._clear_selection_visuals()
        self._draw_item = self.canvas.create_rectangle(
            event.x, event.y, event.x, event.y,
            outline=FRAME_COLOR, width=2,
        )
        self._show_zoom(event)

    def _start_resize(self, event, anchor):
        self._mode = "resize"
        self._anchor = anchor
        self._sel0 = self._selected
        self._down = (event.x, event.y)
        self._show_zoom(event)

    def _start_move(self, event):
        self._mode = "move"
        self._sel0 = self._selected
        self._down = (event.x, event.y)
        self._show_zoom(event)

    def _start_move_stroke(self, event, s):
        self._mode = "mstroke"
        self._move_stroke = s
        self._stroke_selected = s

        self._clear_stroke_selection_visuals()

        self._move_sel0 = (event.x, event.y)
        self._move_px, self._move_py = event.x, event.y
        self._move_ghost = self._stroke_ghost(s)

        L.info(f"Захвачен элемент: {s['type']}")

    def _stroke_ghost(self, s):
        items = []
        t = s["type"]

        if t in ("blur", "eraser") and s.get("shape") == "rect" and len(s.get("points", [])) >= 2:
            p0, p1 = s["points"][:2]
            items.append((
                "rect",
                self.canvas.create_rectangle(
                    p0[0], p0[1], p1[0], p1[1],
                    outline="#ffffff",
                    width=2,
                    dash=(4, 4),
                ),
            ))
            return items

        if t in ("pen", "line", "arrow", "eraser", "blur"):
            pts = []
            for x, y in s["points"]:
                pts += [x, y]
            kw = {}
            if t == "arrow":
                kw["arrow"] = "last"
            if t in ("eraser", "blur"):
                kw = {"fill": "#ffffff", "width": max(2, s["width"]),
                      "dash": (4, 4), "capstyle": "round", "joinstyle": "round"}
            else:
                kw = dict(kw, fill=s["color"], width=s["width"],
                          capstyle="round", joinstyle="round")
            items.append(("line", self.canvas.create_line(*pts, **kw)))
        elif t in ("rect", "ellipse"):
            p0, p1 = s["points"]
            if t == "rect":
                items.append(("rect", self.canvas.create_rectangle(
                    p0[0], p0[1], p1[0], p1[1], outline=s["color"], width=s["width"])))
            else:
                items.append(("oval", self.canvas.create_oval(
                    p0[0], p0[1], p1[0], p1[1], outline=s["color"], width=s["width"])))
        elif t == "text":
            items.append(("text", self.canvas.create_text(
                s["x"], s["y"], text=s["text"], fill=s["color"],
                font=("Arial", s.get("size", TEXT_SIZE)), anchor="nw")))
        return items

    def _commit_move_stroke(self):
        dx = self._move_px - self._move_sel0[0]
        dy = self._move_py - self._move_sel0[1]
        s = self._move_stroke
        for _, item in self._move_ghost:
            try:
                self.canvas.delete(item)
            except tk.TclError:
                pass
        self._move_ghost = []
        self._move_stroke = None
        if (dx, dy) == (0, 0):
            self._update_stroke_selection()
            return
        if s["type"] == "text":
            s["x"] += dx
            s["y"] += dy
        else:
            s["points"] = [(x + dx, y + dy) for x, y in s["points"]]
        s["_cache"] = None

        self._invalidate_blur_preview()
        if s["type"] == "blur":
            self._blur_base_cache = None

        self._refresh_bright()
        self._update_stroke_selection()

        L.info(f"Перемещён элемент: {s['type']}")

    def _hit_stroke(self, x, y, allow_blur=True):
        for s in reversed(self._strokes):
            if s.get("type") == "eraser":
                continue
            if s.get("type") == "blur" and not allow_blur:
                continue
            if self._stroke_hit(s, x, y):
                return s
        return None

    def _stroke_hit(self, s, x, y):
        t = s["type"]

        if t in ("blur", "eraser") and s.get("shape") == "rect" and len(s.get("points", [])) >= 2:
            p0, p1 = s["points"][:2]
            tol = 10

            return (
                min(p0[0], p1[0]) - tol <= x <= max(p0[0], p1[0]) + tol
                and min(p0[1], p1[1]) - tol <= y <= max(p0[1], p1[1]) + tol
            )

        tol = max(s.get("width", 4) / 2 + 6, 12)

        if t in ("pen", "line", "arrow", "eraser", "blur"):
            pts = s["points"]
            for i in range(len(pts) - 1):
                if self._dist_pt_seg(x, y, pts[i], pts[i + 1]) <= tol:
                    return True
            return False
        if t in ("rect", "ellipse"):
            p0, p1 = s["points"]
            return (min(p0[0], p1[0]) - tol <= x <= max(p0[0], p1[0]) + tol
                    and min(p0[1], p1[1]) - tol <= y <= max(p0[1], p1[1]) + tol)
        if t == "text":
            bbox = self._text_bbox(s["text"], s.get("size", TEXT_SIZE))
            return (s["x"] + bbox[0] - tol <= x <= s["x"] + bbox[2] + tol
                    and s["y"] + bbox[1] - tol <= y <= s["y"] + bbox[3] + tol)
        return False

    def _start_stroke(self, event):
        self._clear_stroke_selection()

        if self._tool == "text":
            self._add_text_stroke(event)
            return
        s = {
            "type": self._tool,
            "color": self._color,
            "width": self._width_v,
            "points": [(event.x, event.y)],
        }
        if self._tool in ("blur", "eraser"):
            s["shape"] = "rect"

        if self._tool == "blur":
            s["shape"] = "rect"
            s["blur_radius"] = max(24, min(s["width"] * 3, 48))

            if getattr(self, "_blur_preview_after", None) is not None:
                try:
                    self.after_cancel(self._blur_preview_after)
                except Exception:
                    pass
                self._blur_preview_after = None

            self._invalidate_blur_preview()

            if self._selected is not None and self._bright_rgb is not None:
                lx, ly, rx, ry = self._selected
                if rx > lx and ry > ly and self._bright_rgb.size == (rx - lx, ry - ly):
                    self._blur_preview_base = self._bright_rgb.copy()
                    self._blur_preview_box = self._selected
        self._stroke = s
        s["item"] = self._stroke_preview(s)

    def _stroke_preview(self, s):
        if s["type"] == "eraser":
            return self.canvas.create_rectangle(
                s["points"][0][0], s["points"][0][1],
                s["points"][0][0], s["points"][0][1],
                outline="#ff5555",
                width=2,
                dash=(4, 3),
            )

        x0, y0 = s["points"][0]

        if s["type"] == "blur":
            return self.canvas.create_rectangle(
                x0, y0, x0, y0,
                outline="#00d4aa",
                width=2,
                dash=(4, 3),
            )

        if s["type"] == "pen":
            return self.canvas.create_line(
                x0, y0, x0, y0, fill=s["color"],
                width=s["width"], capstyle="round", joinstyle="round",
            )
        if s["type"] == "line":
            return self.canvas.create_line(x0, y0, x0, y0, fill=s["color"],
                                           width=s["width"], capstyle="round")
        if s["type"] == "arrow":
            return self.canvas.create_line(x0, y0, x0, y0, fill=s["color"],
                                           width=s["width"], arrow="last")
        if s["type"] == "rect":
            return self.canvas.create_rectangle(x0, y0, x0, y0, outline=s["color"],
                                                 width=s["width"])
        return self.canvas.create_oval(x0, y0, x0, y0, outline=s["color"], width=s["width"])

    def _update_stroke(self, event):
        s = self._stroke
        x1, y1 = event.x, event.y
        if s["type"] in ("eraser", "blur"):
            if len(s["points"]) == 1:
                s["points"].append((x1, y1))
            else:
                s["points"][1] = (x1, y1)

            if s.get("item") is not None:
                x0, y0 = s["points"][0]
                lx, rx = sorted((x0, x1))
                ly, ry = sorted((y0, y1))
                self.canvas.coords(s["item"], lx, ly, rx, ry)

            if s["type"] == "blur":
                self._schedule_blur_preview()
            else:
                self._erase_preview()
            return
        if s["type"] == "pen":
            s["points"].append((x1, y1))
            coords = []
            for x, y in s["points"]:
                coords += [x, y]
            self.canvas.coords(s["item"], *coords)
        else:
            if len(s["points"]) == 1:
                s["points"].append((x1, y1))
            else:
                s["points"][1] = (x1, y1)
            x0, y0 = s["points"][0]
            self.canvas.coords(s["item"], x0, y0, x1, y1)

    def _erase_preview(self):
        if self._selected is None or self._bright_rgb is None:
            return
        lx, ly, rx, ry = self._selected
        box = (lx, ly, rx, ry)
        if self._bright_box != box:
            self._bright_rgb = self._crop_rendered(box, fast=True)
            self._bright_box = box
            self._bright_base = self._image.crop(box).convert("RGB")
        cw, ch = self._bright_rgb.size
        if cw <= 0 or ch <= 0:
            return
        pts = self._stroke.get("points", [])
        if len(pts) < 1:
            return
        x0, y0 = pts[0]
        x1, y1 = pts[-1]
        ex0 = min(max(min(x0, x1), lx), rx)
        ey0 = min(max(min(y0, y1), ly), ry)
        ex1 = min(max(max(x0, x1), lx), rx)
        ey1 = min(max(max(y0, y1), ly), ry)
        if ex1 <= ex0 or ey1 <= ey0:
            return
        ox, oy = ex0 - lx, ey0 - ly
        self._bright_rgb.paste(
            self._bright_base.crop((ex0 - lx, ey0 - ly, ex1 - lx, ey1 - ly)),
            (ox, oy),
        )
        self._bright_photo = ImageTk.PhotoImage(self._bright_rgb)
        self.canvas.itemconfigure(self._bright_item, image=self._bright_photo)

    def _commit_stroke(self):
        s = self._stroke
        self._stroke = None

        if getattr(self, "_blur_preview_after", None) is not None:
            try:
                self.after_cancel(self._blur_preview_after)
            except Exception:
                pass
            self._blur_preview_after = None

        if s.get("item") is not None:
            self.canvas.delete(s["item"])
            s["item"] = None

        if "item" in s:
            del s["item"]

        if s["type"] in ("blur", "eraser"):
            if len(s.get("points", [])) < 2:
                self._invalidate_blur_preview()
                self._refresh_bright()
                return

            p0, p1 = s["points"][0], s["points"][1]

            lx, rx = sorted((p0[0], p1[0]))
            ly, ry = sorted((p0[1], p1[1]))

            if rx - lx < 3 or ry - ly < 3:
                self._invalidate_blur_preview()
                self._refresh_bright()
                return

            s["shape"] = "rect"
            s["points"] = [(lx, ly), (rx, ry)]

        else:
            if s["type"] == "pen" and len(s["points"]) < 2:
                s["points"] = [s["points"][0], s["points"][0]]

            if s["type"] in ("line", "arrow", "rect", "ellipse") and len(s["points"]) < 2:
                self._invalidate_blur_preview()
                return

        self._strokes.append(s)

        self._invalidate_blur_preview()
        if s["type"] == "blur":
            self._blur_base_cache = None

        self._refresh_bright()

    def _add_text_stroke(self, event):
        if getattr(self, "_text_entry", None) is not None:
            self._flush_text_entry(self._text_entry)
        self._open_text_entry(event.x, event.y)

    def _edit_text_stroke(self, s):
        if getattr(self, "_text_entry", None) is not None:
            self._flush_text_entry(self._text_entry)
        if s not in self._strokes:
            return
        self._select_stroke(s)
        self._text_edit_stroke = s
        self._open_text_entry(
            s.get("x", 0), s.get("y", 0),
            initial=s.get("text", ""),
            color=s.get("color", self._color),
        )

    def _open_text_entry(self, x, y, initial="", color=None):
        entry = tk.Text(
            self, width=14, height=1, wrap="char", undo=True,
            font=TEXT_FONT,
            bg="#2b2b2b", fg=color or self._color,
            insertbackground="#ffffff",
            selectbackground="#00d4aa", selectforeground="#000000",
            relief="flat", highlightthickness=0,
        )
        self._text_entry = entry
        entry.place(x=x, y=y)
        if initial:
            entry.insert("1.0", initial)
        entry.focus_set()
        entry.mark_set("insert", "end")
        entry.see("end")

        def grow(_ev=None):
            try:
                row = int(entry.index("end-1c").split(".")[0])
                text = entry.get("1.0", "end-1c")
            except tk.TclError:
                return
            h = min(max(row, 1), 10)
            if h != int(entry.cget("height")):
                entry.configure(height=h)
            w = _text_widget_width(text)
            if w != int(entry.cget("width")):
                entry.configure(width=w)

        def newline(_ev=None):
            entry.insert("insert", "\n")
            return "break"

        def save(_ev=None):
            self._flush_text_entry(entry, force=True)
            return "break"

        def cancel(_ev=None):
            self._close_text_entry(entry)
            return "break"

        def undo(_ev=None):
            try:
                entry.edit_undo()
            except tk.TclError:
                pass
            return "break"

        entry.bind("<KeyRelease>", grow)
        entry.bind("<Control-Return>", newline)
        entry.bind("<Shift-Return>", newline)
        entry.bind("<Return>", save)
        entry.bind("<Escape>", cancel)
        entry.bind("<Control-z>", undo)
        entry.bind("<FocusOut>", lambda _ev: self.after(10, self._flush_text_entry, entry))
        grow()

        def reassert_cursor():
            entry = self._text_entry
            if entry is None:
                return
            try:
                if not entry.winfo_exists():
                    return
            except tk.TclError:
                return
            try:
                if self.focus_get() is not entry:
                    entry.focus_force()
                    entry.mark_set("insert", "end")
                    entry.see("end")
            except tk.TclError:
                pass

        self.after(120, reassert_cursor)
        self.after(350, reassert_cursor)

    def _close_text_entry(self, entry=None):
        if entry is None:
            entry = self._text_entry
        if self._text_entry is entry:
            self._text_entry = None
        self._text_edit_stroke = None
        if entry is not None:
            try:
                entry.destroy()
            except tk.TclError:
                pass

    def _flush_text_entry(self, entry=None, force=False):
        if entry is None:
            entry = self._text_entry
        if entry is None:
            return
        try:
            if not entry.winfo_exists():
                return
        except tk.TclError:
            return
        if not force and self._text_entry is entry and self.focus_get() is entry:
            return
        text = entry.get("1.0", "end-1c").rstrip("\n")
        x = entry.winfo_x()
        y = entry.winfo_y()
        edit = getattr(self, "_text_edit_stroke", None)
        self._close_text_entry(entry)
        if text:
            if edit is not None and edit in self._strokes:
                edit["text"] = text
                edit["_cache"] = None
                self._refresh_bright()
                self._update_stroke_selection()
                L.info("Отредактирован текстовый элемент")
            else:
                self._strokes.append({
                    "type": "text", "x": x, "y": y, "text": text,
                    "color": self._color, "size": TEXT_SIZE,
                })
                self._refresh_bright()
        else:
            if edit is not None and edit in self._strokes:
                self._strokes.remove(edit)
                self._clear_stroke_selection()
                self._refresh_bright()
                L.info("Удалён пустой текстовый элемент")
        self.focus_force()

    def _undo_stroke(self):
        if not self._strokes:
            return

        s = self._strokes.pop()

        if getattr(self, "_stroke_selected", None) is s:
            self._clear_stroke_selection()

        L.info("Отменён последний штрих")

        self._invalidate_blur_preview()
        if s.get("type") == "blur":
            self._blur_base_cache = None

        if self._refresh_after is not None:
            try:
                self.after_cancel(self._refresh_after)
            except Exception:
                pass
            self._refresh_after = None

        self.after_idle(self._flush_refresh)

    # ---------------- direct element editing ----------------

    def _clear_stroke_selection(self):
        self._stroke_selected = None
        self._clear_stroke_selection_visuals()

    def _clear_stroke_selection_visuals(self):
        try:
            if getattr(self, "_stroke_sel_frame", None) is not None:
                self.canvas.delete(self._stroke_sel_frame)
        except tk.TclError:
            pass

        self._stroke_sel_frame = None

        for item in getattr(self, "_stroke_handle_items", []):
            try:
                self.canvas.delete(item)
            except tk.TclError:
                pass

        self._stroke_handle_items = []
        self._stroke_handle_map = {}

        for name in ("_stroke_edit_btn", "_stroke_edit_btn_text"):
            item = getattr(self, name, None)
            if item is not None:
                try:
                    self.canvas.delete(item)
                except tk.TclError:
                    pass
            setattr(self, name, None)

    def _select_stroke(self, s):
        self._stroke_selected = s
        self._update_stroke_selection()

    def _update_stroke_selection(self):
        self._clear_stroke_selection_visuals()

        s = getattr(self, "_stroke_selected", None)
        strokes = getattr(self, "_strokes", [])

        if s is None or s not in strokes:
            self._stroke_selected = None
            return

        bbox = self._stroke_bbox(s)
        if bbox is None:
            return

        lx, ly, rx, ry = bbox
        pad = 6

        try:
            self._stroke_sel_frame = self.canvas.create_rectangle(
                lx - pad, ly - pad, rx + pad, ry + pad,
                outline="#00d4aa", width=1, dash=(4, 3),
            )
        except tk.TclError:
            self._stroke_sel_frame = None

        handles = []

        if s.get("type") in ("line", "arrow") and len(s.get("points", [])) >= 2:
            for i, p in enumerate(s["points"][:2]):
                handles.append((p[0], p[1], f"point:{i}"))
        else:
            cx = (lx + rx) / 2.0
            cy = (ly + ry) / 2.0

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

        k = max(4, HANDLE // 2)

        for hx, hy, name in handles:
            try:
                item = self.canvas.create_rectangle(
                    hx - k, hy - k, hx + k, hy + k,
                    fill="#00d4aa", outline="#ffffff", width=1,
                )
            except tk.TclError:
                continue

            self._stroke_handle_items.append(item)
            self._stroke_handle_map[item] = name

        if s.get("type") == "text":
            size = 22
            bx = min(rx + pad + 2, self._vw - size - 4)
            by = max(ly - pad - size - 2, 4)
            try:
                btn = self.canvas.create_rectangle(
                    bx, by, bx + size, by + size,
                    fill="#2b2b2b", outline="#00d4aa", width=1,
                )
                txt = self.canvas.create_text(
                    bx + size / 2, by + size / 2, text="✏",
                    fill="#ffffff", font=("Segoe UI Symbol", 12),
                )
                self._stroke_edit_btn = btn
                self._stroke_edit_btn_text = txt
            except tk.TclError:
                self._stroke_edit_btn = None
                self._stroke_edit_btn_text = None

        try:
            if self._stroke_sel_frame is not None:
                self.canvas.tag_raise(self._stroke_sel_frame)

            for item in self._stroke_handle_items:
                self.canvas.tag_raise(item)

            for name in ("_stroke_edit_btn", "_stroke_edit_btn_text"):
                item = getattr(self, name, None)
                if item is not None:
                    self.canvas.tag_raise(item)
        except tk.TclError:
            pass

    def _stroke_bbox(self, s):
        t = s.get("type")
        pts = s.get("points", [])

        if t in ("line", "arrow"):
            if len(pts) < 2:
                return None

            xs = [p[0] for p in pts]
            ys = [p[1] for p in pts]

            return min(xs), min(ys), max(xs), max(ys)

        if t == "text":
            bb = self._text_bbox(s.get("text", ""), s.get("size", TEXT_SIZE))
            x = s.get("x", 0)
            y = s.get("y", 0)

            return x + bb[0], y + bb[1], x + bb[2], y + bb[3]

        if t in ("blur", "eraser") and s.get("shape") == "rect" and len(pts) >= 2:
            p0, p1 = pts[:2]

            return (
                min(p0[0], p1[0]),
                min(p0[1], p1[1]),
                max(p0[0], p1[0]),
                max(p0[1], p1[1]),
            )

        if t in ("rect", "ellipse"):
            if len(pts) < 2:
                return None

            p0, p1 = pts[:2]

            return (
                min(p0[0], p1[0]),
                min(p0[1], p1[1]),
                max(p0[0], p1[0]),
                max(p0[1], p1[1]),
            )

        if t in ("pen", "eraser", "blur"):
            if not pts:
                return None

            xs = [p[0] for p in pts]
            ys = [p[1] for p in pts]

            return min(xs), min(ys), max(xs), max(ys)

        return None

    def _start_stroke_resize(self, event, handle):
        s = getattr(self, "_stroke_selected", None)
        if s is None:
            return

        self._mode = "sresize"
        self._stroke_resize_handle = handle
        self._stroke_edit_orig = copy.deepcopy(s)
        self._down = (event.x, event.y)

    def _update_stroke_resize(self, event):
        s = getattr(self, "_stroke_selected", None)
        orig = getattr(self, "_stroke_edit_orig", None)
        handle = getattr(self, "_stroke_resize_handle", None)

        if s is None or orig is None or handle is None:
            return

        x = self._clamp(event.x, 0, self._vw)
        y = self._clamp(event.y, 0, self._vh)

        if s.get("type") in ("line", "arrow") and handle.startswith("point:"):
            try:
                idx = int(handle.split(":", 1)[1])
            except ValueError:
                return

            if len(s.get("points", [])) > idx:
                s["points"][idx] = (x, y)

            self._invalidate_stroke_cache(s)
            self._update_stroke_selection()
            self._request_refresh(20)

            return

        ob = self._stroke_bbox(orig)
        if ob is None:
            return

        box = self._resize_bbox(ob, handle, x, y)
        self._apply_bbox_to_stroke(s, orig, box, handle)

        self._invalidate_stroke_cache(s)
        self._update_stroke_selection()
        self._request_refresh(20)

    def _commit_stroke_resize(self):
        s = getattr(self, "_stroke_selected", None)

        self._stroke_resize_handle = None
        self._stroke_edit_orig = None

        if s is not None:
            self._invalidate_stroke_cache(s)

            if s.get("type") == "blur":
                self._blur_base_cache = None

            self._refresh_bright()
            self._update_stroke_selection()

    def _resize_bbox(self, box, handle, x, y):
        lx, ly, rx, ry = box

        if "e" in handle:
            rx = x
        if "w" in handle:
            lx = x
        if "s" in handle:
            ry = y
        if "n" in handle:
            ly = y

        if rx < lx:
            lx, rx = rx, lx
        if ry < ly:
            ly, ry = ry, ly

        if rx - lx < MIN_SIZE:
            rx = lx + MIN_SIZE
        if ry - ly < MIN_SIZE:
            ry = ly + MIN_SIZE

        return lx, ly, rx, ry

    def _apply_bbox_to_stroke(self, s, orig, box, handle):
        left, top, right, bottom = box
        t = s.get("type")

        if t in ("rect", "ellipse"):
            s["points"] = [(left, top), (right, bottom)]
            return

        if t in ("blur", "eraser") and s.get("shape") == "rect":
            s["points"] = [(left, top), (right, bottom)]
            return

        if t == "text":
            ob = self._stroke_bbox(orig)
            if ob is None:
                return

            ow = max(1.0, float(ob[2] - ob[0]))
            oh = max(1.0, float(ob[3] - ob[1]))

            nw = max(1.0, float(right - left))
            nh = max(1.0, float(bottom - top))

            if handle in ("e", "w"):
                scale = nw / ow
            elif handle in ("n", "s"):
                scale = nh / oh
            else:
                scale = max(nw / ow, nh / oh)

            size = max(8, int(round(float(orig.get("size", TEXT_SIZE)) * scale)))
            s["size"] = size

            bb = self._text_bbox(s.get("text", ""), size)
            s["x"] = left - bb[0]
            s["y"] = top - bb[1]

            return

        pts = orig.get("points", [])
        if not pts:
            return

        ob = self._stroke_bbox(orig)
        if ob is None:
            return

        ol, ot, oright, obottom = ob

        ow = max(1e-6, float(oright - ol))
        oh = max(1e-6, float(obottom - ot))

        nw = max(1e-6, float(right - left))
        nh = max(1e-6, float(bottom - top))

        s["points"] = [
            (
                left + (px - ol) * nw / ow,
                top + (py - ot) * nh / oh,
            )
            for px, py in pts
        ]

        if t in ("pen", "eraser", "blur"):
            scale = (nw / ow + nh / oh) / 2.0

            if "width" in orig:
                s["width"] = max(1, int(round(float(orig["width"]) * scale)))

            if t == "blur" and "blur_radius" in orig:
                s["blur_radius"] = max(1, int(round(float(orig["blur_radius"]) * scale)))

    def _invalidate_stroke_cache(self, s):
        try:
            s["_cache"] = None
        except Exception:
            pass

        self._invalidate_blur_preview()

        if s.get("type") == "blur":
            self._blur_base_cache = None

    def _delete_selected_stroke(self, event=None):
        if getattr(self, "_text_entry", None) is not None:
            return

        s = getattr(self, "_stroke_selected", None)
        strokes = getattr(self, "_strokes", [])

        if s is None or s not in strokes:
            return

        strokes.remove(s)

        self._clear_stroke_selection()
        self._invalidate_blur_preview()

        self._blur_base_cache = None
        self._refresh_bright()

        L.info("Удалён выбранный элемент")

    def _invalidate_blur_preview(self):
        self._blur_preview_base = None
        self._blur_preview_box = None
        self._blur_preview_small_base = None
        self._blur_preview_small_key = None

    def _schedule_blur_preview(self):
        if getattr(self, "closed", False) or getattr(self, "_bright_item", None) is None:
            return

        if getattr(self, "_blur_preview_after", None) is None:
            try:
                self._blur_preview_after = self.after(20, self._flush_blur_preview)
            except (tk.TclError, RuntimeError):
                self._blur_preview_after = None

    def _flush_blur_preview(self):
        self._blur_preview_after = None

        if getattr(self, "closed", False):
            return

        try:
            if not self.winfo_exists():
                return
        except tk.TclError:
            return

        self._blur_preview()

    def _blur_preview(self):
        if self._selected is None or self._bright_item is None:
            return

        if self._stroke is None or self._stroke.get("type") != "blur":
            return

        lx, ly, rx, ry = self._selected
        w, h = rx - lx, ry - ly
        if w <= 0 or h <= 0:
            return

        box = (lx, ly, rx, ry)

        base = getattr(self, "_blur_preview_base", None)
        base_box = getattr(self, "_blur_preview_box", None)

        if base is None or base_box != box or base.size != (w, h):
            if self._bright_rgb is not None and self._bright_rgb.size == (w, h):
                base = self._bright_rgb.copy()
            else:
                base = self._crop_rendered(box, fast=True)

            self._blur_preview_base = base
            self._blur_preview_box = box
            self._blur_preview_small_base = None
            self._blur_preview_small_key = None

        max_preview = 640
        scale = min(1.0, max_preview / max(w, h))

        if scale < 1.0:
            small_key = (box, max_preview)
            small = getattr(self, "_blur_preview_small_base", None)

            if small is None or getattr(self, "_blur_preview_small_key", None) != small_key:
                small = base.resize(
                    (max(1, int(w * scale)), max(1, int(h * scale))),
                    Image.BILINEAR,
                )
                self._blur_preview_small_base = small
                self._blur_preview_small_key = small_key
        else:
            small = base

        preview = self._render_blur_preview_on_small(small, self._stroke, box, scale)

        if scale < 1.0:
            preview = preview.resize((w, h), Image.BILINEAR)

        self._bright_rgb = preview.convert("RGB")
        self._bright_box = box
        self._bright_base = base
        self._bright_photo = ImageTk.PhotoImage(self._bright_rgb)
        self.canvas.itemconfigure(self._bright_item, image=self._bright_photo)

    def _render_blur_preview_on_small(self, small_img, s, box, scale):
        if s is None or len(s.get("points", [])) < 2:
            return small_img.copy()

        lx, ly, rx, ry = box
        sw, sh = small_img.size

        if sw <= 0 or sh <= 0:
            return small_img.copy()

        if s.get("shape") == "rect":
            p0, p1 = s["points"][:2]

            x0 = int(round((min(p0[0], p1[0]) - lx) * scale))
            y0 = int(round((min(p0[1], p1[1]) - ly) * scale))
            x1 = int(round((max(p0[0], p1[0]) - lx) * scale))
            y1 = int(round((max(p0[1], p1[1]) - ly) * scale))

            x0 = min(max(x0, 0), sw)
            y0 = min(max(y0, 0), sh)
            x1 = min(max(x1, 0), sw)
            y1 = min(max(y1, 0), sh)

            if x1 <= x0 or y1 <= y0:
                return small_img.copy()

            crop = small_img.crop((x0, y0, x1, y1))
            radius = max(2.0, float(s.get("blur_radius", 12)) * scale)
            blurred = self._blur_image(crop, radius)

            out = small_img.copy()
            out.paste(blurred, (x0, y0))
            return out

        pts = []
        for x, y in s["points"]:
            px = (min(max(x, lx), rx) - lx) * scale
            py = (min(max(y, ly), ry) - ly) * scale
            pts.append((px, py))

        width = max(1.0, float(s.get("width", 16)) * scale)
        radius = max(2.0, float(s.get("blur_radius", 12)) * scale)

        mask = Image.new("L", (sw, sh), 0)
        d = ImageDraw.Draw(mask)

        d.line(
            pts,
            fill=255,
            width=max(1, int(width)),
            joint="curve",
        )

        r = width / 2.0
        for px, py in (pts[0], pts[-1]):
            d.ellipse((px - r, py - r, px + r, py + r), fill=255)

        blurred = small_img.filter(
            ImageFilter.GaussianBlur(max(2, int(radius * 0.7)))
        )

        return Image.composite(blurred, small_img, mask)

    def _request_refresh(self, delay=40):
        if self.closed or self._bright_item is None:
            return
        if self._refresh_after is None:
            self._refresh_after = self.after(delay, self._flush_refresh)

    def _flush_refresh(self):
        self._refresh_after = None
        if self.closed or not self.winfo_exists():
            return
        t0 = time.perf_counter()
        self._refresh_bright()
        L.info(f"Перерисовка превью: {(time.perf_counter() - t0) * 1000:.0f} мс")

    def _refresh_bright(self):
        if self._bright_item is None or self._selected is None:
            return
        lx, ly, rx, ry = self._selected
        self._bright_rgb = self._crop_rendered((lx, ly, rx, ry), fast=True)
        if (
            self._bright_photo is not None
            and self._bright_photo.width() == self._bright_rgb.size[0]
            and self._bright_photo.height() == self._bright_rgb.size[1]
        ):
            self._bright_photo.paste(self._bright_rgb)
        else:
            self._bright_photo = ImageTk.PhotoImage(self._bright_rgb)
            self.canvas.itemconfigure(self._bright_item, image=self._bright_photo)
        self._last_box = (lx, ly, rx, ry)
        self._bright_box = self._last_box
        self._bright_base = self._image.crop((lx, ly, rx, ry)).convert("RGB")
