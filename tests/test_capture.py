import os

import pytest
from PIL import Image

from src.core import capture


class TestSanitizeFilename:
    def test_replaces_forbidden_characters(self):
        assert capture._sanitize_filename('a<b>c:d/e\\f|g?h*i') == "a_b_c_d_e_f_g_h_i"

    def test_keeps_unicode_letters(self):
        assert capture._sanitize_filename("Скриншот 2026") == "Скриншот 2026"

    def test_strips_trailing_dots_and_spaces(self):
        assert capture._sanitize_filename("  report...  ") == "report"

    def test_empty_name_falls_back(self):
        assert capture._sanitize_filename("   ") == "ScreenShoter"

    def test_reserved_device_name_is_prefixed(self):
        assert capture._sanitize_filename("nul") == "_nul"
        assert capture._sanitize_filename("CON.png") == "_CON.png"

    def test_long_name_is_truncated(self):
        assert len(capture._sanitize_filename("x" * 400)) == 150


class TestSaveImage:
    def _image(self):
        return Image.new("RGB", (8, 8), (10, 20, 30))

    def test_saves_png(self, tmp_path):
        path = capture.save_image(self._image(), str(tmp_path), "shot", "png", 100)
        assert os.path.isfile(path)
        assert path.endswith(".png")
        with Image.open(path) as saved:
            assert saved.format == "PNG"
            assert saved.size == (8, 8)

    def test_saves_jpeg_with_quality(self, tmp_path):
        path = capture.save_image(self._image(), str(tmp_path), "shot", "jpeg", 55)
        assert path.endswith(".jpg")
        with Image.open(path) as saved:
            assert saved.format == "JPEG"

    def test_does_not_overwrite_collision(self, tmp_path):
        first = capture.save_image(self._image(), str(tmp_path), "shot", "png")
        second = capture.save_image(self._image(), str(tmp_path), "shot", "png")
        assert first != second
        assert os.path.basename(second) == "shot_1.png"

    def test_out_of_range_quality_is_clamped(self, tmp_path):
        path = capture.save_image(self._image(), str(tmp_path), "shot", "jpg", 500)
        assert os.path.isfile(path)

    def test_creates_missing_directory(self, tmp_path):
        target = tmp_path / "nested" / "shots"
        path = capture.save_image(self._image(), str(target), "shot", "png")
        assert os.path.dirname(path) == str(target)


@pytest.mark.parametrize("quality", ["bad", None, -5, 0])
def test_invalid_quality_does_not_crash(tmp_path, quality):
    path = capture.save_image(
        Image.new("RGB", (4, 4)), str(tmp_path), "shot", "jpg", quality
    )
    assert os.path.isfile(path)
