import ctypes

HWND_TOPMOST = -1
SWP_NOSIZE = 0x0001
SWP_NOMOVE = 0x0002
SWP_NOACTIVATE = 0x0010
SW_HIDE = 0
SW_SHOW = 1
_user32 = ctypes.windll.user32

_TRAY_CLASSES = ("Shell_TrayWnd", "Shell_SecondaryTrayWnd")
WNDENUMPROC = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)


def _enum_trays(callback):
    @WNDENUMPROC
    def proc(hwnd, _lp):
        if callback(hwnd):
            return False
        return True

    _user32.EnumWindows(proc, 0)


def hide_taskbars():
    state = []

    def collect(hwnd):
        buf = ctypes.create_unicode_buffer(128)
        if _user32.GetClassNameW(hwnd, buf, 128) and buf.value in _TRAY_CLASSES:
            if _user32.IsWindowVisible(hwnd):
                _user32.ShowWindow(hwnd, SW_HIDE)
                state.append(hwnd)
        return False

    _enum_trays(collect)
    return state


def restore_taskbars(hwnds):
    for hwnd in hwnds:
        try:
            _user32.ShowWindow(hwnd, SW_SHOW)
        except Exception:
            pass


def restore_all_taskbars():
    handles = []

    def collect2(hwnd):
        buf = ctypes.create_unicode_buffer(128)
        if _user32.GetClassNameW(hwnd, buf, 128) and buf.value in _TRAY_CLASSES:
            handles.append(hwnd)
        return False

    _enum_trays(collect2)
    restore_taskbars(handles)
