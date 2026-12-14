import re
import tomllib
from pathlib import Path

import pytest

import bootstrap
from src import version

ROOT = Path(__file__).resolve().parents[1]


def test_version_is_semver():
    assert re.fullmatch(r"\d+\.\d+\.\d+", version.__version__)


def test_pyproject_version_matches():
    data = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    assert data["project"]["version"] == version.__version__


def test_python_requirement_is_consistent():
    data = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    assert data["project"]["requires-python"] == ">=%d.%d" % version.MIN_PYTHON
    assert bootstrap.MIN_PYTHON == version.MIN_PYTHON


@pytest.mark.parametrize("path", ["LICENSE", "README.md", "README.en.md", "THIRD_PARTY_NOTICES.md"])
def test_public_files_exist(path):
    assert (ROOT / path).is_file()


def test_readme_mentions_supported_python():
    text = (ROOT / "README.md").read_text(encoding="utf-8")
    assert "3.11" in text
    assert "3.8" not in text
