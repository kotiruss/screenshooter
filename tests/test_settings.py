import json
import os

import pytest

from src.core import settings


@pytest.fixture
def config_file(tmp_path, monkeypatch):
    path = tmp_path / "config.json"
    monkeypatch.setattr(settings, "CONFIG_PATH", str(path))
    return path


@pytest.fixture
def widths_file(tmp_path, monkeypatch):
    path = tmp_path / "tool_widths.json"
    monkeypatch.setattr(settings, "TOOL_WIDTHS_PATH", str(path))
    return path


def test_normalize_path_expands_user():
    result = settings.normalize_path("~/shots")
    assert result == os.path.normpath(os.path.join(os.path.expanduser("~"), "shots"))


def test_normalize_path_returns_fallback_for_empty_value(tmp_path):
    assert settings.normalize_path("", fallback=str(tmp_path)) == str(tmp_path)
    assert settings.normalize_path(None, fallback=str(tmp_path)) == str(tmp_path)


def test_normalize_path_rejects_foreign_user_profile(tmp_path, monkeypatch):
    monkeypatch.setenv("USERNAME", "alice")
    foreign = r"C:\Users\bob\Pictures\ScreenShoter"
    assert settings.normalize_path(foreign, fallback=str(tmp_path)) == str(tmp_path)


def test_normalize_path_accepts_current_user_profile(tmp_path, monkeypatch):
    monkeypatch.setenv("USERNAME", "alice")
    local = r"C:\Users\alice\Pictures\ScreenShoter"
    assert settings.normalize_path(local, fallback=str(tmp_path)) == local


def test_save_and_load_roundtrip(config_file, tmp_path):
    cfg = settings._defaults()
    cfg["save_dir"] = str(tmp_path)
    cfg["format"] = "jpg"
    cfg["jpeg_quality"] = 77
    cfg["auto_save"] = False

    assert settings.save(cfg)
    loaded = settings.load()

    assert loaded["save_dir"] == str(tmp_path)
    assert loaded["format"] == "jpg"
    assert loaded["jpeg_quality"] == 77
    assert loaded["auto_save"] is False


def test_load_handles_corrupt_json(config_file, tmp_path):
    config_file.write_text("{ this is not json", encoding="utf-8")
    loaded = settings.load()
    assert loaded["format"] == settings.DEFAULTS["format"]
    assert loaded["jpeg_quality"] == 100


def test_load_coerces_bad_types(config_file):
    config_file.write_text(
        json.dumps({"format": "webp", "jpeg_quality": 1000, "auto_save": 0}),
        encoding="utf-8",
    )
    loaded = settings.load()
    assert loaded["format"] == "png"
    assert loaded["jpeg_quality"] == 100
    assert loaded["auto_save"] is False


def test_load_replaces_blank_template(config_file):
    config_file.write_text(json.dumps({"filename_template": "   "}), encoding="utf-8")
    assert settings.load()["filename_template"] == settings.DEFAULTS["filename_template"]


def test_tool_widths_roundtrip(widths_file):
    widths = settings.load_tool_widths()
    assert widths == settings.TOOL_WIDTHS_DEFAULTS
    assert widths_file.is_file()

    assert settings.save_tool_widths({"pen": 9, "bad-key": 1})
    loaded = settings.load_tool_widths()
    assert loaded["pen"] == 9
    assert "bad-key" not in loaded


def test_tool_widths_ignore_wrong_types(widths_file):
    widths_file.write_text(json.dumps({"pen": "thick", "blur": 30}), encoding="utf-8")
    loaded = settings.load_tool_widths()
    assert loaded["pen"] == settings.TOOL_WIDTHS_DEFAULTS["pen"]
    assert loaded["blur"] == 30
