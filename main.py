import os
import sys

import version

MIN_PYTHON = version.MIN_PYTHON


def _fatal_dialog(message):
    """Показывает ошибку даже в pythonw.exe, где нет консоли."""
    try:
        import ctypes

        ctypes.windll.user32.MessageBoxW(
            None, str(message), "ScreenShoter", 0x00000010
        )
        return
    except Exception:
        pass
    try:
        sys.stderr.write(str(message) + "\n")
    except Exception:
        pass


if sys.version_info < MIN_PYTHON:
    _fatal_dialog(
        "ScreenShoter требует Python 3.11 или новее.\n\n"
        "Сейчас запущен Python %d.%d.%d.\n\n"
        "Установите новый Python с сайта python.org или запустите "
        "start.bat — он сам найдёт подходящую версию."
        % (sys.version_info[0], sys.version_info[1], sys.version_info[2])
    )
    raise SystemExit(1)

import queue
import subprocess
import threading
import time

import logger as L
import paths
import settings as S

L.setup()

try:
    import tkinter as tk

    import customtkinter as ctk
    from PIL import Image, ImageDraw

    from capture import (
        capture_all,
        copy_to_clipboard,
        log_dpi_state,
        save_image,
        set_dpi_aware,
    )
    from hotkeys import GlobalHotKeys
    from overlay import RegionSelector, restore_all_taskbars
    from shortcuts import bind_shortcuts
    from single_instance import ensure_single_instance, remove_pid_file
except Exception as exc:
    L.exception("Не удалось загрузить зависимости: %r" % (exc,))
    _fatal_dialog(
        "Не удалось запустить ScreenShoter: не загружены зависимости.\n\n"
        "%r\n\n"
        "Запустите setup.bat — он установит всё необходимое.\n"
        "Подробности: %s"
        % (exc, L.log_path() or "logs\\setup.log")
    )
    raise SystemExit(1)

set_dpi_aware()

ensure_single_instance()

try:
    import pystray

    HAVE_TRAY = True
    L.info("Трей (pystray) доступен")
except Exception as exc:
    HAVE_TRAY = False
    L.warning("Трей недоступен: %r" % (exc,))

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

        L.info(f"Старт ScreenShoter {version.__version__} (PID={os.getpid()})")
        L.info(f"Конфигурация: {self.cfg}")

        ctk.set_appearance_mode(self.cfg.get("theme", "dark"))
        ctk.set_default_color_theme("blue")
        self.root = ctk.CTk()
        self.root.report_callback_exception = lambda t, v, tb: L.exception(
            f"Необработанная ошибка в обработчике Tk: {t!r}: {v}"
        )
        log_dpi_state()
        self.root.title(f"ScreenShoter {version.__version__}")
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

        self._init_tray()
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)
        self.root.after(80, self.poll)
        bind_shortcuts(self.root)

        if HAVE_TRAY and self.cfg.get("start_in_tray", True):
            self.root.withdraw()

    def _init_tray(self):
        if not HAVE_TRAY:
            return
        menu = pystray.Menu(
            pystray.MenuItem("Открыть", lambda *a: self.events.put(("open",))),
            pystray.MenuItem("Сделать снимок", lambda *a: self.events.put(("hotkey", "region"))),
            pystray.MenuItem("Настройки", lambda *a: self.events.put(("settings",))),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Перезапустить", lambda *a: self.events.put(("restart",))),
            pystray.MenuItem("Выход", lambda *a: self.events.put(("quit",))),
        )
        self.tray = pystray.Icon("ScreenShoter", _make_tray_image(), "ScreenShoter", menu)
        threading.Thread(target=self.tray.run, daemon=True).start()

    def poll(self):
        try:
            while True:
                self._handle(self.events.get_nowait())
        except queue.Empty:
            pass
        except Exception as exc:
            L.exception(f"Ошибка обработки события: {exc!r}")
            try:
                self.toast("Ошибка обработки события", error=True)
            except Exception:
                pass
        finally:
            # Перепланирование обязательно: иначе цикл событий умрёт при ошибке.
            try:
                self.root.after(80, self.poll)
            except (tk.TclError, RuntimeError):
                pass

    def _handle(self, ev):
        kind = ev[0]
        if kind == "hotkey":
            hotkey_name = ev[1] if len(ev) > 1 else None
            if hotkey_name in ("printscreen", "region"):
                label = (
                    self.hotkeys.printscreen_hotkey or "PrintScreen"
                    if hotkey_name == "printscreen"
                    else self.hotkeys.region_hotkey or self.cfg.get("region_hotkey_pref", "Ctrl+Shift+A")
                )
                L.info(f"Горячая клавиша ({label}): выделение области")
                self.start_selection()
            else:
                L.warning(f"Неизвестный хоткей: {hotkey_name}")
        elif kind == "settings":
            self.open_settings()
        elif kind == "open":
            L.info("Открытие главного окна из трея")
            self.root.deiconify()
            self.root.lift()
            self.root.focus_force()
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
        try:
            sel = RegionSelector(self.root, self._shot_img, self._on_selected)
        except Exception as exc:
            L.exception(f"Не удалось открыть окно выделения: {exc!r}")
            # Оверлей мог скрыть панели задач до падения — возвращаем гарантированно.
            restore_all_taskbars()
            self._shot_img = None
            try:
                self.toast("Не удалось открыть окно выделения", error=True)
            except Exception:
                pass
            if self.cfg.get("minimize_to_tray", True) and HAVE_TRAY:
                self.root.withdraw()
            else:
                self.root.deiconify()
            return
        self._pending_overlay = sel
        while not sel.closed:
            try:
                self.root.update()
            except tk.TclError:
                break
            time.sleep(0.008)
        self._pending_overlay = None
        self.root.update_idletasks()
        if self.cfg.get("minimize_to_tray", True) and HAVE_TRAY:
            self.root.withdraw()
        else:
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
            reason = getattr(self._pending_overlay, "_close_reason", "")
            if reason == "ocr":
                L.info("Выделение закрыто после успешного OCR")
            else:
                L.info("Выделение отменено")
            self._shot_img = None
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
        self.root.deiconify()
        self.root.lift()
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
        if getattr(sys, "frozen", False):
            args = [sys.executable] + list(sys.argv[1:])
            cwd = paths.APP_DIR
        else:
            script = os.path.join(paths.APP_DIR, "main.py")
            args = [sys.executable, script] + list(sys.argv[1:])
            cwd = paths.APP_DIR
        try:
            subprocess.Popen(args, cwd=cwd)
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
        self._min_tray_var = tk.BooleanVar(value=bool(cfg.get("minimize_to_tray", True)))
        ctk.CTkCheckBox(self, text="Сворачивать в трей при закрытии", variable=self._min_tray_var).grid(
            row=row, column=0, sticky="w", padx=20, pady=2
        )
        row += 1
        self._start_tray_var = tk.BooleanVar(value=bool(cfg.get("start_in_tray", True)))
        ctk.CTkCheckBox(self, text="Запускать сразу в трее", variable=self._start_tray_var).grid(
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

        self._dialog_controller = self
        self.bind("<Control-s>", lambda e: self._save() or "break")
        self.bind("<Control-S>", lambda e: self._save() or "break")

        self.update_idletasks()
        w, h = self.winfo_reqwidth(), self.winfo_reqheight()
        self.geometry(f"{max(w, 600)}x{min(h, self.winfo_screenheight() - 120)}")

    def _pick_folder(self):
        from tkinter import filedialog

        current = S.normalize_path(self._folder_var.get())
        folder = filedialog.askdirectory(initialdir=current)
        if folder:
            self._folder_var.set(folder)

    def _open_folder(self):
        folder = S.normalize_path(self._folder_var.get().strip())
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
        self.cfg["save_dir"] = S.normalize_path(self._folder_var.get())
        self.cfg["filename_template"] = self._tpl_var.get()
        self.cfg["format"] = "png" if self._fmt_var.get() == "PNG (100%)" else "jpg"
        self.cfg["jpeg_quality"] = self._quality_var.get()
        self.cfg["copy_to_clipboard"] = self._clip_var.get()
        self.cfg["auto_save"] = self._clip_var2.get()
        self.cfg["minimize_to_tray"] = self._min_tray_var.get()
        self.cfg["start_in_tray"] = self._start_tray_var.get()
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


def _log_thread_exception(args):
    L.exception(
        f"Необработанная ошибка в потоке {args.thread}: {args.exc_type!r}: {args.exc_value}"
    )


def main():
    sys.excepthook = lambda t, v, tb: L.exception(
        f"Необработанная ошибка: {t!r}: {v}"
    )
    if hasattr(threading, "excepthook"):
        threading.excepthook = _log_thread_exception
    try:
        App().run()
    except Exception as exc:
        L.exception(f"Критическая ошибка приложения: {exc!r}")
        remove_pid_file()
        _fatal_dialog(
            "Ошибка запуска ScreenShoter:\n\n%s\n\nПодробности: %s"
            % (exc, L.log_path() or "logs")
        )


if __name__ == "__main__":
    main()
