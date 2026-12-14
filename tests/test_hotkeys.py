import sys

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Windows-only application")

from src.core.hotkeys import PRINT_COMBOS, GlobalHotKeys  # noqa: E402


def test_printscreen_combinations():
    names = [name for name, _, _ in PRINT_COMBOS]
    assert names == [
        "PrintScreen",
        "Ctrl+PrintScreen",
        "Shift+PrintScreen",
        "Alt+PrintScreen",
    ]


def test_disabled_hotkey_clears_active_state(monkeypatch):
    hotkeys = GlobalHotKeys.__new__(GlobalHotKeys)
    hotkeys.printscreen_hotkey = "PrintScreen"
    hotkeys._registered = []
    hotkeys._ids = {}
    monkeypatch.setattr(hotkeys, "_unregister_all", lambda: None)

    hotkeys._apply_internal(False)

    assert hotkeys.printscreen_hotkey is None
