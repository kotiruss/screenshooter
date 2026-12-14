import tkinter as tk
from tkinter import filedialog, scrolledtext

from src.core import logger as L
from src.overlay.shortcuts import bind_shortcuts


class OCRResultWindow(tk.Toplevel):
    def __init__(
        self,
        master,
        text,
        title="Распознанный текст",
        status="",
        on_close=None,
    ):
        super().__init__(master)

        self._on_close_cb = on_close

        self.title(title)
        self.minsize(480, 260)
        self.attributes("-topmost", True)
        self.configure(bg="#1e1e1e")

        self.update_idletasks()

        w = 760
        h = 480

        sw = self.winfo_screenwidth()
        sh = self.winfo_screenheight()

        x = max(0, (sw - w) // 2)
        y = max(0, (sh - h) // 3)

        self.geometry(f"{w}x{h}+{x}+{y}")

        self.text_widget = scrolledtext.ScrolledText(
            self,
            wrap="word",
            undo=True,
            font=("Consolas", 11),
            bg="#111111",
            fg="#eeeeee",
            insertbackground="#ffffff",
            selectbackground="#00d4aa",
            selectforeground="#000000",
            relief="flat",
            padx=8,
            pady=8,
        )

        self.text_widget.pack(
            fill="both",
            expand=True,
            padx=8,
            pady=(8, 4),
        )

        self.text_widget.insert("1.0", text)

        self.status = tk.Label(
            self,
            text=status,
            bg="#1e1e1e",
            fg="#00d4aa",
            anchor="w",
            font=("Segoe UI", 9),
        )

        self.status.pack(
            fill="x",
            padx=10,
        )

        bar = tk.Frame(
            self,
            bg="#1e1e1e",
        )

        bar.pack(
            fill="x",
            padx=8,
            pady=8,
        )

        tk.Button(
            bar,
            text="Копировать",
            command=self._copy,
            padx=12,
        ).pack(side="left")

        tk.Button(
            bar,
            text="Сохранить…",
            command=self._save,
            padx=12,
        ).pack(side="left", padx=6)

        tk.Button(
            bar,
            text="Закрыть",
            command=self.close,
            padx=12,
        ).pack(side="right")

        self.protocol("WM_DELETE_WINDOW", self.close)

        self._dialog_controller = self
        self.bind("<Control-s>", lambda e: self._save() or "break")
        self.bind("<Control-S>", lambda e: self._save() or "break")

        bind_shortcuts(self)

        self.lift()
        self.focus_force()

    def set_text(self, text):
        self.text_widget.delete("1.0", "end")
        self.text_widget.insert("1.0", text)

    def set_status(self, text):
        self.status.configure(text=text)

    def _copy(self):
        try:
            content = self.text_widget.get("1.0", "end-1c")

            if not content.strip():
                self.status.configure(text="Нет текста для копирования")
                return

            self.clipboard_clear()
            self.clipboard_append(content)

            self.status.configure(text="Скопировано в буфер обмена")

        except Exception as exc:
            L.exception(f"Не удалось скопировать OCR-текст: {exc!r}")
            self.status.configure(text=f"Ошибка копирования: {exc}")

    def _save(self):
        try:
            path = filedialog.asksaveasfilename(
                parent=self,
                defaultextension=".txt",
                initialfile="ocr_text.txt",
                filetypes=[
                    ("Текстовые файлы", "*.txt"),
                    ("Все файлы", "*.*"),
                ],
            )

            if not path:
                return

            content = self.text_widget.get("1.0", "end-1c")

            with open(path, "w", encoding="utf-8") as f:
                f.write(content)

            self.status.configure(text=f"Сохранено: {path}")
            L.info(f"OCR-текст сохранён: {path}")

        except Exception as exc:
            L.exception(f"Не удалось сохранить OCR-текст: {exc!r}")
            self.status.configure(text=f"Ошибка сохранения: {exc}")

    def close(self):
        cb = self._on_close_cb
        self._on_close_cb = None

        try:
            self.destroy()
        except tk.TclError:
            pass

        if cb is not None:
            try:
                cb()
            except Exception:
                L.exception("Ошибка callback при закрытии OCR-окна")
