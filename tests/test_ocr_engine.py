import pytest

from src.overlay import ocr_engine


@pytest.mark.parametrize(
    ("text", "expected_zero"),
    [
        ("", True),
        ("   ", True),
        ("... --- !!!", True),
        ("Hello 123", False),
        ("Привет, мир!", False),
    ],
)
def test_text_score_detects_meaningful_text(text, expected_zero):
    score = ocr_engine._text_score(text)
    assert (score == 0) is expected_zero


def test_text_score_prefers_dense_text():
    assert ocr_engine._text_score("Hello world 123") > ocr_engine._text_score("H")


def test_choose_languages_prefers_russian_then_english(tmp_path):
    (tmp_path / "eng.traineddata").write_bytes(b"")
    (tmp_path / "rus.traineddata").write_bytes(b"")
    assert ocr_engine._choose_languages(str(tmp_path)) == "rus+eng"


def test_choose_languages_without_russian(tmp_path):
    (tmp_path / "eng.traineddata").write_bytes(b"")
    assert ocr_engine._choose_languages(str(tmp_path)) == "eng"


def test_choose_languages_empty_directory(tmp_path):
    assert ocr_engine._choose_languages(str(tmp_path)) == "eng"
    assert ocr_engine._choose_languages(None) == "eng"
