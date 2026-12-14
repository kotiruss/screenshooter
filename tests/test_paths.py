import os
import sys

import pytest

from src.core import paths


def test_probe_creates_directory(tmp_path):
    target = tmp_path / "data"
    assert paths._probe(str(target)) is True
    assert target.is_dir()
    assert not list(target.glob(".write_test_*"))


def test_probe_fails_for_file_path(tmp_path):
    blocker = tmp_path / "file"
    blocker.write_text("x", encoding="utf-8")
    assert paths._probe(str(blocker)) is False


def test_data_dir_honours_environment_override(tmp_path, monkeypatch):
    override = tmp_path / "override"
    monkeypatch.setenv("SCREENSHOTER_DATA_DIR", str(override))
    monkeypatch.setattr(paths, "_data_dir", None)
    try:
        assert paths.data_dir() == os.path.abspath(str(override))
        assert override.is_dir()
    finally:
        monkeypatch.setattr(paths, "_data_dir", None)


def test_config_and_widths_live_in_data_dir(monkeypatch, tmp_path):
    monkeypatch.setenv("SCREENSHOTER_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(paths, "_data_dir", None)
    try:
        assert paths.config_path() == os.path.join(os.path.abspath(str(tmp_path)), "config.json")
        assert paths.tool_widths_path() == os.path.join(
            os.path.abspath(str(tmp_path)), "tool_widths.json"
        )
        assert paths.logs_dir() == os.path.join(os.path.abspath(str(tmp_path)), "logs")
    finally:
        monkeypatch.setattr(paths, "_data_dir", None)


def test_default_save_dir_is_absolute():
    result = paths.default_save_dir()
    assert os.path.isabs(result)
    assert result.lower().endswith(paths.APP_NAME.lower())


@pytest.mark.skipif(sys.platform != "win32", reason="uses the Windows registry")
def test_pictures_dir_is_absolute():
    assert os.path.isabs(paths.pictures_dir())
