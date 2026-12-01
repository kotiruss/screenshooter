import ctypes
import queue
import threading
import time
from ctypes import wintypes

import logger as L

user32 = ctypes.windll.user32

WM_HOTKEY = 0x0312
WM_QUIT = 0x0012
VK_SNAPSHOT = 0x2C
VK_A = 0x41

MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_WIN = 0x0008
MOD_NOREPEAT = 0x4000

PRINT_COMBOS = [
    ("PrintScreen", 0, VK_SNAPSHOT),
    ("Ctrl+PrintScreen", MOD_CONTROL | MOD_NOREPEAT, VK_SNAPSHOT),
    ("Shift+PrintScreen", MOD_SHIFT | MOD_NOREPEAT, VK_SNAPSHOT),
    ("Alt+PrintScreen", MOD_ALT | MOD_NOREPEAT, VK_SNAPSHOT),
]

REGION_COMBOS = [
    ("Ctrl+Shift+A", MOD_CONTROL | MOD_SHIFT | MOD_NOREPEAT, VK_A),
    ("Ctrl+Alt+A", MOD_CONTROL | MOD_ALT | MOD_NOREPEAT, VK_A),
    ("Ctrl+Win+Alt+Shift+A", MOD_CONTROL | MOD_WIN | MOD_ALT | MOD_SHIFT | MOD_NOREPEAT, VK_A),
]


class GlobalHotKeys(threading.Thread):
    def __init__(self, events):
        super().__init__(daemon=True, name="hotkeys")
        self.events = events
        self._registered = []
        self._ids = {}
        self._next_id = 1
        self._alive = False
        self.region_hotkey = None
        self.printscreen_hotkey = None
        self._cmd_q = queue.Queue()

    def _register(self, vk, mods, label):
        hk_id = self._next_id
        self._next_id += 1
        ok = bool(user32.RegisterHotKey(None, hk_id, mods, vk))
        if ok:
            self._registered.append(hk_id)
            self._ids[hk_id] = label
        return ok

    def _unregister_all(self):
        for hk_id in self._registered:
            user32.UnregisterHotKey(None, hk_id)
        self._registered.clear()
        self._ids.clear()

    def apply(self, enable_printscreen, enable_region, preferred=None, timeout=5.0):
        if not self.is_alive():
            L.error("Нить горячих клавиш не запущена — регистрация пропущена")
            return
        done = threading.Event()
        self._cmd_q.put(("apply", enable_printscreen, enable_region, preferred, done))
        if not done.wait(timeout):
            L.error("Таймаут обработки команды apply в нити горячих клавиш")

    def _apply_internal(self, enable_printscreen, enable_region, preferred):
        self._unregister_all()
        if not enable_printscreen and not enable_region:
            self.region_hotkey = None
            self.printscreen_hotkey = None
            L.info("Горячие клавиши отключены")
            return
        if enable_region and enable_printscreen:
            self._apply_region(preferred)
            self._apply_printscreen()
        elif enable_region:
            self.printscreen_hotkey = None
            L.info("PrintScreen отключена пользователем")
            self._apply_region(preferred)
        else:
            self.region_hotkey = None
            L.info("Выделение области отключено пользователем")
            self._apply_printscreen()

    def _apply_region(self, preferred):
        combos = list(REGION_COMBOS)
        if preferred:
            preferred = self._normalize(preferred)
            combos = [c for c in REGION_COMBOS if c[0] == preferred] + [c for c in REGION_COMBOS if c[0] != preferred]
        self.region_hotkey = None
        for name, mods, vk in combos:
            if self._register(vk, mods, "region"):
                self.region_hotkey = name
                if name != preferred:
                    L.warning(f"Комбинация {preferred} занята другой программой, используется {name}")
                else:
                    L.info(f"Зарегистрирована комбинация выделения: {name}")
                self.events.put(("hotkey_active", name))
                break
        if self.region_hotkey is None:
            L.error("Все комбинации выделения области заняты другими программами")
            self.events.put(("warn", "Не удалось занять комбинации для выделения области"))

    def _apply_printscreen(self):
        self.printscreen_hotkey = None
        for name, mods, vk in PRINT_COMBOS:
            if self._register(vk, mods, "printscreen"):
                self.printscreen_hotkey = name
                if name != "PrintScreen":
                    L.warning(f"PrintScreen занята другой программой, используется {name}")
                else:
                    L.info(f"Зарегистрирована клавиша: {name}")
                self.events.put(("printkeys_active", name))
                break
        if self.printscreen_hotkey is None:
            L.error("PrintScreen и все её комбинации заняты другими программами")
            self.events.put(("warn", "Не удалось занять клавишу Print Screen и её комбинации (конфликт с другой программой)"))

    @staticmethod
    def _normalize(name):
        if not name:
            return None
        base = name.replace(" ", "").lower()
        for c in REGION_COMBOS:
            if c[0].replace(" ", "").lower() == base:
                return c[0]
        return None

    def run(self):
        self._alive = True
        msg = wintypes.MSG()
        try:
            while self._alive:
                try:
                    self._drain_commands()
                    if not self._alive:
                        break
                    if user32.PeekMessageW(ctypes.byref(msg), None, 0, 0, 1):
                        if msg.message == WM_QUIT:
                            self._alive = False
                            break
                        if msg.message == WM_HOTKEY:
                            self.events.put(("hotkey", self._ids.get(msg.wParam)))
                        else:
                            user32.TranslateMessage(ctypes.byref(msg))
                            user32.DispatchMessageW(ctypes.byref(msg))
                    else:
                        time.sleep(0.01)
                except Exception as exc:
                    # Нить хоткеев должна переживать любые ошибки, иначе
                    # приложение молча перестанет реагировать на клавиши.
                    L.exception(f"Ошибка в нити горячих клавиш: {exc!r}")
                    time.sleep(0.05)
        finally:
            self._alive = False
            self._unregister_all()

    def _drain_commands(self):
        while True:
            try:
                cmd = self._cmd_q.get_nowait()
            except queue.Empty:
                return
            if cmd[0] == "stop":
                self._alive = False
            elif cmd[0] == "apply":
                _, enable_ps, enable_rg, pref, done = cmd
                self._apply_internal(enable_ps, enable_rg, pref)
                done.set()

    def stop(self):
        self._alive = False
        self._cmd_q.put(("stop",))
