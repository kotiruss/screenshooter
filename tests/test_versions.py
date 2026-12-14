import os
import re
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

import bootstrap
import pytest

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


@pytest.mark.parametrize(
    "path",
    ["LICENSE", "README.md", "docs/README.en.md", "docs/THIRD_PARTY_NOTICES.md"],
)
def test_public_files_exist(path):
    assert (ROOT / path).is_file()


def test_project_root_has_no_application_modules():
    assert not list(ROOT.glob("*.py"))


def test_bootstrap_imports_from_any_working_directory(tmp_path):
    # Регрессия из старой раскладки: bootstrap лежал в корне и делал
    # `import version`, что ломалось при запуске из другого каталога/копии.
    script = ROOT / "scripts" / "bootstrap.py"
    code = "import runpy; runpy.run_path(%r, run_name='bootstrap_probe')" % str(script)
    result = subprocess.run(
        [sys.executable, "-c", code],
        cwd=str(tmp_path),
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr


def test_bootstrap_explains_incomplete_copy(tmp_path):
    # Копия без src/ раньше падала голым traceback: "No module named ...".
    # Пользователь должен увидеть причину и ссылку на релизы, а подробности —
    # в logs\setup.log.
    root = tmp_path / "ScreenShoter"
    (root / "scripts").mkdir(parents=True)
    shutil.copy2(ROOT / "scripts" / "bootstrap.py", root / "scripts" / "bootstrap.py")

    env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
    env["PYTHONIOENCODING"] = "utf-8"
    result = subprocess.run(
        [sys.executable, str(root / "scripts" / "bootstrap.py"), "--check"],
        cwd=str(tmp_path),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=env,
    )

    output = result.stdout + result.stderr
    assert result.returncode == 2, output
    assert "Traceback (most recent call last)" not in output
    assert "Папка программы неполная" in output
    assert "releases" in output

    log = root / "logs" / "setup.log"
    assert log.is_file()
    assert "ModuleNotFoundError" in log.read_text(encoding="utf-8")


def test_start_bat_explains_broken_layout():
    text = (ROOT / "start.bat").read_text(encoding="utf-8", errors="replace")
    assert "scripts\\bootstrap.py" in text
    assert "src\\main.py" in text
    assert "releases" in text


def test_readme_mentions_supported_python():
    text = (ROOT / "README.md").read_text(encoding="utf-8")
    assert "3.11" in text
    assert "3.8" not in text


def test_main_runs_as_a_script_from_outside_the_project(tmp_path):
    """Лаунчер запускает src/main.py файлом: пакет src должен находиться и так."""
    script = ROOT / "src" / "main.py"
    proc = subprocess.run(
        [sys.executable, str(script), "--version"],
        cwd=str(tmp_path),
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout.strip() == version.__version__
