import sys

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Windows-only application")

from hotkeys import GlobalHotKeys  # noqa: E402


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("Ctrl+Shift+A", "Ctrl+Shift+A"),
        ("ctrl+shift+a", "Ctrl+Shift+A"),
        ("  Ctrl+Shift+A  ", "Ctrl+Shift+A"),
        ("Ctrl + Shift + A", "Ctrl+Shift+A"),
        ("Ctrl+Alt+A", "Ctrl+Alt+A"),
        ("Ctrl+Win+Alt+Shift+A", "Ctrl+Win+Alt+Shift+A"),
    ],
)
def test_normalize_known_combinations(raw, expected):
    assert GlobalHotKeys._normalize(raw) == expected


@pytest.mark.parametrize("raw", ["", None, "Ctrl+Q", "PrintScreen"])
def test_normalize_unknown_combinations(raw):
    assert GlobalHotKeys._normalize(raw) is None
