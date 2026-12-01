import tkinter as tk
import tkinter.ttk as ttk


def _resolve_editable(widget):
    if isinstance(widget, (tk.Text, tk.Entry, ttk.Entry)):
        return widget
    inner = getattr(widget, "_entry", None) or getattr(widget, "_textbox", None)
    if isinstance(inner, (tk.Text, tk.Entry)):
        return inner
    return None


def _copy(event, widget):
    try:
        if isinstance(widget, tk.Text):
            text = widget.get("sel.first", "sel.last")
        elif isinstance(widget, (tk.Entry, ttk.Entry)):
            if widget.selection_present():
                i1 = widget.index("sel.first")
                i2 = widget.index("sel.last")
                text = widget.get()[i1:i2]
            else:
                text = ""
        else:
            text = ""

        if text:
            widget.clipboard_clear()
            widget.clipboard_append(text)
            widget.update()
    except tk.TclError:
        pass


def _cut(event, widget):
    try:
        if isinstance(widget, tk.Text):
            text = widget.get("sel.first", "sel.last")
            widget.delete("sel.first", "sel.last")
        elif isinstance(widget, (tk.Entry, ttk.Entry)):
            if widget.selection_present():
                i1 = widget.index("sel.first")
                i2 = widget.index("sel.last")
                text = widget.get()[i1:i2]
                widget.delete(i1, i2)
            else:
                text = ""
        else:
            text = ""

        if text:
            widget.clipboard_clear()
            widget.clipboard_append(text)
            widget.update()
    except tk.TclError:
        pass


def _paste(event, widget):
    try:
        try:
            clip = widget.clipboard_get()
        except tk.TclError:
            clip = ""

        if clip:
            if isinstance(widget, tk.Text):
                try:
                    widget.delete("sel.first", "sel.last")
                except tk.TclError:
                    pass
                widget.insert(tk.INSERT, clip)
            elif isinstance(widget, (tk.Entry, ttk.Entry)):
                try:
                    if widget.selection_present():
                        i1 = widget.index("sel.first")
                        i2 = widget.index("sel.last")
                        widget.delete(i1, i2)
                except tk.TclError:
                    pass
                widget.insert(tk.INSERT, clip)
    except tk.TclError:
        pass


def _select_all_text(widget):
    widget.tag_add(tk.SEL, "1.0", tk.END)
    widget.mark_set(tk.INSERT, "1.0")
    widget.see(tk.INSERT)


def _select_all_entry(widget):
    widget.select_range(0, tk.END)
    widget.icursor(tk.END)


def _undo(widget):
    try:
        widget.edit_undo()
    except tk.TclError:
        pass


def _redo(widget):
    try:
        widget.edit_redo()
    except tk.TclError:
        pass


def handle_control_key(event):
    widget = event.widget
    editable = _resolve_editable(widget)

    if editable is None:
        return None

    keysym = getattr(event, "keysym", "").lower()
    char = getattr(event, "char", "").lower()
    keycode = getattr(event, "keycode", 0)

    is_c = keysym in ("c", "с") or char in ("c", "с") or keycode == 67
    is_v = keysym in ("v", "м") or char in ("v", "м") or keycode == 86
    is_x = keysym in ("x", "ч") or char in ("x", "ч") or keycode == 88
    is_a = keysym in ("a", "ф") or char in ("a", "ф") or keycode == 65
    is_z = keysym in ("z", "я") or char in ("z", "я") or keycode == 90
    is_y = keysym in ("y", "н") or char in ("y", "н") or keycode == 89
    is_s = keysym in ("s", "ы") or char in ("s", "ы") or keycode == 83

    if is_c:
        _copy(event, editable)
        return "break"

    if is_v:
        _paste(event, editable)
        return "break"

    if is_x:
        _cut(event, editable)
        return "break"

    if is_a:
        if isinstance(editable, tk.Text):
            _select_all_text(editable)
        elif isinstance(editable, (tk.Entry, ttk.Entry)):
            _select_all_entry(editable)
        return "break"

    if is_z:
        _undo(editable)
        return "break"

    if is_y:
        _redo(editable)
        return "break"

    if is_s:
        top = widget.winfo_toplevel()
        if hasattr(top, "_dialog_controller") and hasattr(top._dialog_controller, "_save"):
            try:
                top._dialog_controller._save()
                return "break"
            except Exception:
                pass

    return None


def bind_shortcuts(widget):
    """Глобально привязывает горячие клавиши с Ctrl (один раз на корневое окно)."""
    try:
        root = widget._root()
        if not getattr(root, "_ctrl_shortcuts_bound", False):
            root.bind_all("<Control-KeyPress>", handle_control_key)
            root._ctrl_shortcuts_bound = True
    except Exception:
        pass
