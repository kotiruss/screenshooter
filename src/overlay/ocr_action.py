import threading
import tkinter as tk

from src.core import logger as L

from .ocr_engine import is_available, recognize_text, unload_ocr
from .ocr_window import OCRResultWindow


class OCRActionMixin:
    _ocr_running = False
    _ocr_busy = False
    _ocr_window = None
    _ocr_flash_after = None

    def _run_ocr(self):
        if getattr(self, "_ocr_running", False):
            L.info("OCR уже выполняется, повторный вызов проигнорирован")
            return

        if getattr(self, "_selected", None) is None:
            self._ocr_flash_info("OCR: сначала выделите область")
            return

        self._hide_zoom()

        lx, ly, rx, ry = self._selected

        if rx - lx < 4 or ry - ly < 4:
            self._ocr_flash_info("OCR: область слишком маленькая")
            return

        if not is_available():
            self._show_ocr_error(
                "Tesseract OCR недоступен.\n\n"
                "Проверьте, что в папке tessdata есть tesseract.exe. "
                "Можно также установить Tesseract-OCR в систему или "
                "переустановить зависимости через setup.bat.",
                status="Tesseract недоступен",
            )
            return

        s = getattr(self, "_scale", 1.0)
        box = (
            int(round(lx * s)),
            int(round(ly * s)),
            int(round(rx * s)),
            int(round(ry * s)),
        )

        # Исходное изображение с применённой замазкой (блюром),
        # чтобы замазанные области не распознавались.
        img = self._crop_for_ocr(box)

        self._ocr_running = True
        self._ocr_busy = True

        self._ocr_set_icon_busy(True)
        self._ocr_set_status("OCR: распознавание текста…")

        L.info(
            f"OCR: запуск для области ({lx}, {ly}, {rx}, {ry}) лог. ед., "
            f"scale={s:.4f} → кроп {box}"
        )

        threading.Thread(
            target=self._ocr_worker,
            args=(img,),
            daemon=True,
        ).start()

    def _ocr_worker(self, img):
        try:
            text, ms = recognize_text(img)

        except Exception as exc:
            L.exception(f"Ошибка Tesseract OCR: {exc!r}")
            self._ocr_after(
                0,
                lambda e=str(exc): self._ocr_finish_error(e),
            )

        else:
            self._ocr_after(
                0,
                lambda t=text, m=ms: self._ocr_finish_success(t, m),
            )

        finally:
            unload_ocr()

    def _ocr_finish_success(self, text, ms):
        self._ocr_running = False
        self._ocr_busy = False

        if not self._ocr_alive():
            return

        self._ocr_set_icon_busy(False)
        self._ocr_set_status("")

        L.info(f"OCR: завершено за {ms} мс, символов: {len(text)}")

        if not text.strip():
            L.info("OCR: текст не найден в выбранной области")
            self._ocr_flash_info("OCR: текст не найден")
            return

        if not self._ocr_copy_to_clipboard(text):
            return

        L.info(f"OCR: текст скопирован в буфер обмена ({len(text)} символов), задача выполнена")

        # Задача выполнена — завершаем редактор без сохранения скриншота.
        self._done(None, reason="ocr")

    def _ocr_copy_to_clipboard(self, text):
        """
        Копирует распознанный текст в буфер обмена.
        Возвращает True при успехе.
        Сначала пробуем Win32 API — такие данные переживают закрытие окна
        и выход приложения (обычный Tk-буфер сбрасывается при destroy).
        При неудаче — обычное Tk-копирование через корневое окно.
        """
        if not text:
            L.info("OCR: пустой текст не копируется в буфер обмена")
            return False

        if self._win32_copy(text):
            return True

        win = getattr(self, "master", self) or self

        try:
            win.clipboard_clear()
            win.clipboard_append(text)
            return True
        except tk.TclError as exc:
            L.exception(f"Не удалось скопировать OCR-текст в буфер обмена: {exc!r}")
            self._show_ocr_error(str(exc), status="Ошибка копирования в буфер обмена")
            return False

    @staticmethod
    def _win32_copy(text):
        try:
            import ctypes

        except ImportError:
            return False

        user32 = ctypes.windll.user32
        kernel32 = ctypes.windll.kernel32

        # HGLOBAL/HANDLE — 64-битные указатели; без restype/argtypes ctypes
        # усекает их до int либо не может передать.
        kernel32.GlobalAlloc.restype = ctypes.c_void_p
        kernel32.GlobalLock.restype = ctypes.c_void_p
        kernel32.GlobalLock.argtypes = [ctypes.c_void_p]
        kernel32.GlobalFree.argtypes = [ctypes.c_void_p]
        kernel32.GlobalUnlock.argtypes = [ctypes.c_void_p]
        user32.SetClipboardData.argtypes = [ctypes.c_uint, ctypes.c_void_p]
        msvcrt = ctypes.cdll.msvcrt
        msvcrt.memcpy.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t]
        msvcrt.memcpy.restype = ctypes.c_void_p

        data = text.encode("utf-16-le") + b"\x00\x00"

        if not user32.OpenClipboard(None):
            return False

        try:
            user32.EmptyClipboard()
            h = kernel32.GlobalAlloc(0x0042, len(data))

            if not h:
                return False

            ptr = kernel32.GlobalLock(h)

            if not ptr:
                kernel32.GlobalFree(h)
                return False

            try:
                ctypes.cdll.msvcrt.memcpy(ptr, data, len(data))
            finally:
                kernel32.GlobalUnlock(h)

            if not user32.SetClipboardData(13, h):
                kernel32.GlobalFree(h)
                return False

            return True

        finally:
            user32.CloseClipboard()

    def _ocr_finish_error(self, err):
        self._ocr_running = False
        self._ocr_busy = False

        if not self._ocr_alive():
            return

        self._ocr_set_icon_busy(False)
        self._ocr_set_status("")

        self._show_ocr_error(err)

    def _show_ocr_window(self, text, title, status=""):
        if self._ocr_window is not None:
            try:
                exists = bool(self._ocr_window.winfo_exists())
            except tk.TclError:
                exists = False

            if exists:
                self._ocr_window.title(title)
                self._ocr_window.set_text(text)
                self._ocr_window.set_status(status)
                self._ocr_window.lift()
                self._ocr_window.focus_force()
                return

            self._ocr_window = None

        # RegionSelector использует глобальный grab.
        # Чтобы окно OCR было интерактивным, grab нужно временно отпустить.
        try:
            self.grab_release()
        except tk.TclError:
            pass

        def _on_close():
            self._ocr_window = None

            if getattr(self, "closed", False):
                return

            try:
                exists = bool(self.winfo_exists())
            except tk.TclError:
                exists = False

            if not exists:
                return

            try:
                self.grab_set_global()
            except tk.TclError:
                try:
                    self.grab_set()
                except tk.TclError:
                    pass

            if hasattr(self, "_force_topmost"):
                self._force_topmost()

            self.focus_force()

        self._ocr_window = OCRResultWindow(
            self,
            text=text,
            title=title,
            status=status,
            on_close=_on_close,
        )

    def _show_ocr_error(self, err, status="Ошибка OCR"):
        msg = f"Ошибка Tesseract OCR:\n\n{err}"

        L.error(f"OCR: {err}")

        self._show_ocr_window(
            text=msg,
            title="Ошибка OCR",
            status=status,
        )

    def _ocr_set_icon_busy(self, busy):
        if hasattr(self, "_refresh_toolbar_fill"):
            try:
                self._refresh_toolbar_fill()
            except tk.TclError:
                pass

    def _ocr_set_status(self, msg):
        try:
            if msg:
                self.canvas.itemconfigure(self._hint, text=msg)
            else:
                self.canvas.itemconfigure(
                    self._hint,
                    text=getattr(self, "_hint_default", ""),
                )
        except tk.TclError:
            pass

    def _ocr_flash_info(self, msg):
        try:
            self.canvas.itemconfigure(self._info, text=msg)
        except tk.TclError:
            return

        if self._ocr_flash_after is not None:
            try:
                self.after_cancel(self._ocr_flash_after)
            except Exception:
                pass

        self._ocr_flash_after = self._ocr_after(
            2500,
            self._ocr_restore_info,
        )

    def _ocr_restore_info(self):
        self._ocr_flash_after = None

        if not self._ocr_alive():
            return

        if getattr(self, "_selected", None):
            lx, ly, rx, ry = self._selected
            self._update_info(lx, ly, rx, ry)
        else:
            try:
                self.canvas.itemconfigure(self._info, text="")
            except tk.TclError:
                pass

    def _ocr_after(self, ms, func):
        try:
            return self.after(ms, func)
        except (tk.TclError, RuntimeError):
            return None

    def _ocr_alive(self):
        if getattr(self, "closed", False):
            return False

        try:
            return bool(self.winfo_exists())
        except tk.TclError:
            return False
