import os
import queue
import subprocess
import sys
import threading
import time
import tkinter as tk

import customtkinter as ctk
from PIL import Image, ImageDraw

import logger as L
import settings as S
from capture import (
    copy_to_clipboard,
    capture_all,
    log_dpi_state,
    save_image,
    set_dpi_aware,
)
from hotkeys import GlobalHotKeys
from overlay import RegionSelector, restore_all_taskbars
from overlay.ocr_engine import is_warmup_done, start_warmup
from single_instance import ensure_single_instance, remove_pid_file

L.setup()

set_dpi_aware()

ensure_single_instance()

try:
    import pystray

    HAVE_TRAY = True
    L.info("Трей (pystray) доступен")
except Exception as exc:
    HAVE_TRAY = False
    L.warning(f"Трей недоступен: {exc!r}")

restore_all_taskbars()


def _make_tray_image():
    img = Image.new("RGB", (64, 64), "#1e1e1e")
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([10, 16, 54, 50], radius=6, outline="#00d4aa", width=4, fill="#121212")
    d.polygon([(22, 36), (30, 36), (32, 30), (40, 30), (42, 36), (46, 36), (46, 44), (22, 44)], fill="#00d4aa")
    return img


class App:
    def __init__(self):
        self.cfg = S.load()
        self.events = queue.Queue()
        self._shot_img = None
        self._pending_overlay = None

        L.info(f"Старт приложения (PID={os.getpid()})")
        L.info(f"Конфигурация: {self.cfg}")

        ctk.set_appearance_mode(self.cfg.get("theme", "dark"))
        ctk.set_default_color_theme("blue")
        self.root = ctk.CTk()
        log_dpi_state()
        self.root.title("ScreenShoter")
        self.root.geometry("460x300")
        self.root.resizable(False, False)

        ctk.CTkLabel(self.root, text="ScreenShoter", font=ctk.CTkFont(size=22, weight="bold")).pack(pady=(18, 4))
        self._lbl_hotkeys = ctk.CTkLabel(
            self.root, text="Программа готовится…",
            text_color="#888888",
        )
        self._lbl_hotkeys.pack()

        self._btn_shot = ctk.CTkButton(
            self.root, text="Сделать снимок", height=42, font=ctk.CTkFont(size=14),
            command=self.start_selection,
        )
        self._btn_shot.pack(pady=(20, 0), padx=50, fill="x")
        self._ocr_warmup_done = False

        self._btn_settings = ctk.CTkButton(
            self.root, text="Настройки", height=36, fg_color="transparent",
            border_width=1, font=ctk.CTkFont(size=13),
            command=self.open_settings,
        )
        self._btn_settings.pack(pady=(10, 0), padx=50, fill="x")

        self.lbl_status = ctk.CTkLabel(self.root, text="", text_color="#00d4aa", wraplength=420)
        self.lbl_status.pack(pady=(10, 0))

        ctk.CTkLabel(
            self.root, text=f"Папка: {self.cfg['save_dir']}",
            text_color="#666666", font=ctk.CTkFont(size=11), wraplength=430,
        ).pack(side="bottom", pady=10)

        self.hotkeys = GlobalHotKeys(self.events)
        self.hotkeys.start()
        self.hotkeys.apply(
            self.cfg.get("hotkey_printscreen", True),
            self.cfg.get("hotkey_region", True),
            self.cfg.get("region_hotkey_pref"),
        )
        self.update_hotkeys_label()

        start_warmup()
        self._btn_shot.configure(state="disabled")
        self.lbl_status.configure(text="Загрузка OCR…", text_color="#e6a23c")

        self._init_tray()
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)
        self.root.after(80, self.poll)

    def _init_tray(self):
        if not HAVE_TRAY:
            return
        menu = pystray.Menu(
            pystray.MenuItem("Сделать снимок", lambda *a: self.events.put(("hotkey", "region"))),
            pystray.MenuItem("Настройки", lambda *a: self.events.put(("settings",))),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Перезапустить", lambda *a: self.events.put(("restart",))),
            pystray.MenuItem("Выход", lambda *a: self.events.put(("quit",))),
        )
        self.tray = pystray.Icon("ScreenShoter", _make_tray_image(), "ScreenShoter", menu)
        threading.Thread(target=self.tray.run, daemon=True).start()

    def poll(self):
        if not self._ocr_warmup_done and is_warmup_done():
            self._ocr_warmup_done = True
            L.info("OCR прогрев завершён — приложение готово")
            self._btn_shot.configure(state="normal")
            self.lbl_status.configure(text="", text_color="#00d4aa")
        try:
            while True:
                self._handle(self.events.get_nowait())
        except queue.Empty:
            pass
        self.root.after(80, self.poll)

    def _handle(self, ev):
        kind = ev[0]
        if kind == "hotkey":
            hotkey_name = ev[1] if len(ev) > 1 else None
            if hotkey_name in ("printscreen", "region"):
                L.info(f"Горячая клавиша: выделение области ({hotkey_name})")
                self.start_selection()
            else:
                L.warning(f"Неизвестный хоткей: {hotkey_name}")
        elif kind == "settings":
            self.open_settings()
        elif kind == "hotkey_active":
            L.info(f"Активная комбинация выделения: {ev[1]}")
            self.update_hotkeys_label()
        elif kind == "printkeys_active":
            L.info(f"Активная клавиша PrintScreen: {ev[1]}")
            self.update_hotkeys_label()
            if ev[1] != "PrintScreen":
                self.toast(f"Клавиша PrintScreen занята другой программой.\nРаботает: {ev[1]}")
        elif kind == "warn":
            L.warning(ev[1])
            self.toast(ev[1], error=True)
        elif kind == "restart":
            self.restart()
        elif kind == "quit":
            self.quit()

    def _hotkey_summary(self):
        parts = []
        if self.cfg.get("hotkey_printscreen", True):
            parts.append(self.hotkeys.printscreen_hotkey or "PrintScreen")
        if self.cfg.get("hotkey_region", True):
            parts.append(self.hotkeys.region_hotkey or self.cfg.get("region_hotkey_pref", "Ctrl+Shift+A"))
        return ", ".join(parts) if parts else "—"

    def update_hotkeys_label(self):
        self._lbl_hotkeys.configure(
            text=f"{self._hotkey_summary()} — выделить область"
        )

    def start_selection(self):
        if not self._ocr_warmup_done:
            L.info("Попытка выделения до завершения прогрева OCR — заблокировано")
            self.toast("Подождите: идёт загрузка OCR…", error=True)
            return
        if self._pending_overlay is not None:
            L.info("Выделение уже активно, повторный вызов проигнорирован")
            return
        L.info("Захват экрана для выделения области")
        try:
            self._shot_img = capture_all()
        except Exception as exc:
            L.exception(f"Ошибка захвата экрана: {exc!r}")
            self.toast("Не удалось захватить экран", error=True)
            return
        self.root.withdraw()
        sel = RegionSelector(self.root, self._shot_img, self._on_selected)
        self._pending_overlay = sel
        while not sel.closed:
            self.root.update()
            time.sleep(0.008)
        self._pending_overlay = None
        self.root.update_idletasks()
        self.root.deiconify()

    def _finalize_capture(self, img):
        if self.cfg.get("copy_to_clipboard", True):
            try:
                copy_to_clipboard(img)
                L.info(f"Изображение {img.size} скопировано в буфер обмена")
            except Exception as exc:
                L.exception(f"Ошибка копирования в буфер: {exc!r}")
                self.toast(f"Не удалось скопировать в буфер: {exc}", error=True)

        if self.cfg.get("auto_save", True):
            try:
                path = save_image(
                    img, self.cfg["save_dir"], self.cfg["filename_template"],
                    self.cfg.get("format", "png"), int(self.cfg.get("jpeg_quality", 100)),
                )
                L.info(f"Снимок сохранён: {path}")
                self.toast(f"Сохранено:\n{path}")
                self.lbl_status.configure(text=f"Сохранено: {path}")
            except Exception as exc:
                L.exception(f"Ошибка сохранения: {exc!r}")
                self.toast(f"Не удалось сохранить: {exc}", error=True)

    def _on_selected(self, region, image=None):
        if not region:
            L.info("Выделение отменено")
            return
        x, y, w, h = region
        L.info(f"Область выделена: ({x}, {y}) {w}x{h}")
        if image is not None:
            img = image
        else:
            img = self._shot_img.crop((x, y, x + w, y + h))
        self._shot_img = None
        self._finalize_capture(img)

    def toast(self, text, error=False):
        t = tk.Toplevel(self.root)
        t.overrideredirect(True)
        t.attributes("-topmost", True)
        bg = "#c0392b" if error else "#1e1e1e"
        tk.Label(t, text=text, bg=bg, fg="white", padx=16, pady=10,
                 wraplength=520, justify="left", font=("Segoe UI", 10)).pack()
        t.update_idletasks()
        w, h = t.winfo_reqwidth(), t.winfo_reqheight()
        t.geometry(f"+{self.root.winfo_screenwidth() - w - 24}+{self.root.winfo_screenheight() - h - 72}")
        t.after(3000, t.destroy)

    def open_settings(self):
        L.info("Открыто окно настроек")
        SettingsWindow(self, self.cfg)

    def on_close(self):
        if self.cfg.get("minimize_to_tray", True) and HAVE_TRAY:
            L.info("Закрытие окна — свёрнуто в трей")
            self.root.withdraw()
            self.toast("ScreenShoter свёрнут в трей. Выход — через меню трея.")
        else:
            self.quit()

    def restart(self):
        L.info("Перезапуск приложения")
        try:
            subprocess.Popen([sys.executable] + sys.argv, cwd=os.getcwd())
        except Exception as exc:
            L.exception(f"Не удалось запустить новый экземпляр: {exc!r}")
            self.toast(f"Не удалось перезапустить: {exc}", error=True)
            return
        self.quit()

    def quit(self):
        L.info("Завершение работы")
        self.hotkeys.stop()
        if HAVE_TRAY:
            try:
                self.tray.stop()
            except Exception as exc:
                L.exception(f"Ошибка остановки трея: {exc!r}")
        remove_pid_file()
        self.root.destroy()
        L.info("Приложение завершено")

    def run(self):
        self.root.mainloop()


class SettingsWindow(ctk.CTkToplevel):
    def __init__(self, app, cfg):
        super().__init__(app.root)
        self.app = app
        self.cfg = cfg
        self.title("Настройки")
        self.resizable(True, True)
        self.minsize(600, 300)
        self.transient(app.root)
        self.grab_set()

        row = 0
        ctk.CTkLabel(self, text="Папка сохранения", font=ctk.CTkFont(size=13, weight="bold")).grid(
            row=row, column=0, sticky="w", padx=20, pady=(16, 4)
        )
        row += 1
        self._folder_var = tk.StringVar(value=cfg["save_dir"])
        ctk.CTkEntry(self, textvariable=self._folder_var).grid(
            row=row, column=0, sticky="ew", padx=(20, 8), pady=4
        )
        ctk.CTkButton(self, text="Обзор", width=70, command=self._pick_folder).grid(
            row=row, column=1, padx=(0, 8), pady=4
        )
        ctk.CTkButton(self, text="Открыть", width=70, command=self._open_folder).grid(
            row=row, column=2, padx=(0, 20), pady=4
        )
        row += 1

        ctk.CTkLabel(self, text="Имя файла (шаблон с датой)", font=ctk.CTkFont(size=13, weight="bold")).grid(
            row=row, column=0, sticky="w", padx=20, pady=(12, 4)
        )
        row += 1
        self._tpl_var = tk.StringVar(value=cfg["filename_template"])
        ctk.CTkEntry(self, textvariable=self._tpl_var).grid(row=row, column=0, columnspan=2, sticky="ew", padx=20, pady=4)
        ctk.CTkLabel(
            self, text="Коды: %Y год, %m месяц, %d день, %H час, %M минута, %S секунда",
            text_color="#666666", font=ctk.CTkFont(size=11),
        ).grid(row=row + 1, column=0, columnspan=2, sticky="w", padx=20, pady=(0, 4))
        row += 2

        ctk.CTkLabel(self, text="Формат", font=ctk.CTkFont(size=13, weight="bold")).grid(
            row=row, column=0, sticky="w", padx=20, pady=(12, 4)
        )
        row += 1
        self._fmt_var = tk.StringVar(value=cfg.get("format", "png"))
        ctk.CTkSegmentedButton(
            self, values=["PNG (100%)", "JPEG"], variable=self._fmt_var,
            command=self._on_format_change,
        ).grid(row=row, column=0, sticky="w", padx=20, pady=4)
        row += 1
        self._quality_label = ctk.CTkLabel(self, text="Качество JPEG: 100", font=ctk.CTkFont(size=12))
        self._quality_label.grid(row=row, column=0, sticky="w", padx=20, pady=(8, 0))
        row += 1
        self._quality_var = tk.IntVar(value=int(cfg.get("jpeg_quality", 100)))
        self._quality_slider = ctk.CTkSlider(
            self, from_=50, to=100, number_of_steps=50, variable=self._quality_var,
            command=lambda v: self._quality_label.configure(text=f"Качество JPEG: {int(v)}"),
        )
        self._quality_slider.grid(row=row, column=0, sticky="ew", padx=20, pady=0)
        self._on_format_change(self._fmt_var.get())
        row += 1

        ctk.CTkLabel(self, text="Поведение", font=ctk.CTkFont(size=13, weight="bold")).grid(
            row=row, column=0, sticky="w", padx=20, pady=(12, 4)
        )
        row += 1
        self._clip_var = tk.BooleanVar(value=bool(cfg.get("copy_to_clipboard", True)))
        ctk.CTkCheckBox(self, text="Копировать в буфер обмена", variable=self._clip_var).grid(
            row=row, column=0, sticky="w", padx=20, pady=2
        )
        row += 1
        self._clip_var2 = tk.BooleanVar(value=bool(cfg.get("auto_save", True)))
        ctk.CTkCheckBox(self, text="Автосохранение в папку", variable=self._clip_var2).grid(
            row=row, column=0, sticky="w", padx=20, pady=2
        )
        row += 1

        ctk.CTkLabel(self, text="Горячие клавиши", font=ctk.CTkFont(size=13, weight="bold")).grid(
            row=row, column=0, sticky="w", padx=20, pady=(12, 4)
        )
        row += 1
        self._hk_ps_var = tk.BooleanVar(value=bool(cfg.get("hotkey_printscreen", True)))
        ctk.CTkCheckBox(self, text="PrintScreen", variable=self._hk_ps_var).grid(
            row=row, column=0, sticky="w", padx=20, pady=2
        )
        row += 1
        self._hk_rg_var = tk.BooleanVar(value=bool(cfg.get("hotkey_region", True)))
        ctk.CTkCheckBox(self, text="Выделение области", variable=self._hk_rg_var).grid(
            row=row, column=0, sticky="w", padx=20, pady=2
        )
        row += 1
        ctk.CTkLabel(self, text="Комбинация (если занята, подставится другая):",
                     text_color="#666666", font=ctk.CTkFont(size=11)).grid(
            row=row, column=0, sticky="w", padx=20, pady=(0, 2)
        )
        row += 1
        self._hk_cmb_var = tk.StringVar(value=cfg.get("region_hotkey_pref", "Ctrl+Shift+A"))
        ctk.CTkOptionMenu(
            self, values=["Ctrl+Shift+A", "Ctrl+Alt+A", "Ctrl+Win+Alt+Shift+A"],
            variable=self._hk_cmb_var, width=260,
        ).grid(row=row, column=0, sticky="w", padx=20, pady=2)
        row += 1

        self._btn_save = ctk.CTkButton(self, text="Сохранить", height=38, command=self._save)
        self._btn_save.grid(row=row, column=0, columnspan=2, sticky="ew", padx=20, pady=(16, 16))

        self.columnconfigure(0, weight=1)

        self.update_idletasks()
        w, h = self.winfo_reqwidth(), self.winfo_reqheight()
        self.geometry(f"{max(w, 600)}x{min(h, self.winfo_screenheight() - 120)}")

    def _pick_folder(self):
        from tkinter import filedialog

        folder = filedialog.askdirectory(initialdir=self._folder_var.get() or ".")
        if folder:
            self._folder_var.set(folder)

    def _open_folder(self):
        folder = self._folder_var.get().strip()
        if not folder:
            return
        try:
            os.makedirs(folder, exist_ok=True)
            os.startfile(folder)
        except Exception as exc:
            L.exception(f"Не удалось открыть папку: {exc!r}")
            self.app.toast(f"Не удалось открыть папку: {exc}", error=True)

    def _on_format_change(self, value):
        if value == "PNG (100%)":
            self._quality_label.configure(text="Качество JPEG: —")
            self._quality_slider.configure(state="disabled")
        else:
            self._quality_label.configure(text=f"Качество JPEG: {self._quality_var.get()}")
            self._quality_slider.configure(state="normal")

    def _save(self):
        self.cfg["save_dir"] = self._folder_var.get()
        self.cfg["filename_template"] = self._tpl_var.get()
        self.cfg["format"] = "png" if self._fmt_var.get() == "PNG (100%)" else "jpg"
        self.cfg["jpeg_quality"] = self._quality_var.get()
        self.cfg["copy_to_clipboard"] = self._clip_var.get()
        self.cfg["auto_save"] = self._clip_var2.get()
        self.cfg["hotkey_printscreen"] = self._hk_ps_var.get()
        self.cfg["hotkey_region"] = self._hk_rg_var.get()
        self.cfg["region_hotkey_pref"] = self._hk_cmb_var.get()
        S.save(self.cfg)
        L.info(f"Настройки сохранены: {self.cfg}")
        self.app.hotkeys.apply(
            self.cfg["hotkey_printscreen"], self.cfg["hotkey_region"],
            self.cfg["region_hotkey_pref"],
        )
        self.app.update_hotkeys_label()
        self.app.lbl_status.configure(text="Настройки сохранены")
        self.destroy()


def main():
    try:
        App().run()
    except Exception as exc:
        L.exception(f"Критическая ошибка приложения: {exc!r}")
        remove_pid_file()
        tk.Tk().withdraw()
        tk.messagebox.showerror("ScreenShoter", f"Ошибка запуска:\n{exc}")


if __name__ == "__main__":
    main()