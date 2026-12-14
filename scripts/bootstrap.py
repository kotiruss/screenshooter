#!/usr/bin/env python
"""Подготовка и запуск ScreenShoter на любом компьютере с Windows.

Скрипт использует только стандартную библиотеку Python, поэтому его можно
запускать системным Python любой версии 3.11+. Он:
  * находит установленный Python (py -3, python, python3, типовые пути);
  * создаёт рядом с программой виртуальное окружение .venv;
  * устанавливает зависимости (при сбое — обязательный минимум);
  * запоминает результат, чтобы следующие запуски были мгновенными;
  * запускает src/main.py через pythonw.exe (без окна консоли).

Параметры:
  --setup-only   только подготовить окружение, не запускать приложение;
  --check        показать состояние окружения и выйти;
  --console      запустить приложение с консолью (python.exe);
  --recreate     удалить .venv и создать заново;
  --force        переустановить зависимости, даже если всё уже готово.
"""

import glob
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
import traceback

# Скрипт лежит в scripts/, данные и .venv — в корне проекта. Корень добавляем
# в sys.path, чтобы импортировать пакет src при запуске из любого каталога.
APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if APP_DIR not in sys.path:
    sys.path.insert(0, APP_DIR)

RELEASES_URL = "https://github.com/kotiruss/screenshooter/releases"


def report_incomplete_copy(exc):
    """Понятный отчёт вместо голого traceback, когда папка скопирована не целиком.

    Типичные случаи: распакован только архив без src/, файлы разных версий
    лежат в одной папке или запускается копия, из которой удалили каталоги.
    """
    text = traceback.format_exc()
    try:
        log_dir = os.path.join(APP_DIR, "logs")
        os.makedirs(log_dir, exist_ok=True)
        with open(os.path.join(log_dir, "setup.log"), "a", encoding="utf-8") as f:
            stamp = time.strftime("%Y-%m-%d %H:%M:%S")
            f.write("[%s] ЗАПУСК НЕВОЗМОЖЕН: папка программы неполная\n" % stamp)
            f.write(text + "\n")
    except Exception:
        pass

    module = getattr(exc, "name", None) or "src"
    lines = [
        "",
        "[ОШИБКА] Папка программы неполная: не найден модуль %r." % module,
        "Скорее всего, архив распакован частично, либо в одной папке лежат",
        "файлы разных версий.",
        "",
        "Что делать:",
        "  1. Скачайте последний архив: " + RELEASES_URL,
        "  2. Распакуйте его в новую пустую папку.",
        "  3. Запустите start.bat уже оттуда; старую папку с новой не смешивайте.",
        "",
        "Полный traceback записан в logs\\setup.log",
        "",
    ]
    for line in lines:
        try:
            print(line, flush=True)
        except Exception:
            pass
    return 2


try:
    from src import version  # noqa: E402
except ModuleNotFoundError as exc:
    sys.exit(report_incomplete_copy(exc))

VENV_DIR = os.path.join(APP_DIR, ".venv")
VENV_PY = os.path.join(VENV_DIR, "Scripts", "python.exe")
VENV_PYW = os.path.join(VENV_DIR, "Scripts", "pythonw.exe")
MARKER_PATH = os.path.join(VENV_DIR, ".screenshooter_ready.json")
REQUIREMENTS_PATH = os.path.join(APP_DIR, "requirements.txt")
MAIN_PATH = os.path.join(APP_DIR, "src", "main.py")

MIN_PYTHON = version.MIN_PYTHON
MARKER_VERSION = 3

REQUIRED_PACKAGES = [
    "customtkinter==6.0.0",
    "darkdetect==0.8.0",
    "packaging==26.4",
    "Pillow==13.0.0",
    "mss==10.2.0",
]

OPTIONAL_PACKAGES = [
    "pystray==0.19.5",
    "six==1.17.0",
    "numpy==2.4.6",
    "opencv-python==5.1.0.95",
    "pytesseract==0.3.13",
]

REQUIRED_IMPORTS = ["customtkinter", "PIL", "mss"]
OPTIONAL_IMPORTS = [
    ("pystray", "значок в системном трее"),
    ("numpy", "распознавание текста (OCR)"),
    ("cv2", "распознавание текста (OCR)"),
    ("pytesseract", "распознавание текста (OCR)"),
]

CREATE_NO_WINDOW = 0x08000000
DETACHED_PROCESS = 0x00000008
CREATE_NEW_PROCESS_GROUP = 0x00000200


# --------------------------------------------------------------------------
# Вспомогательные функции
# --------------------------------------------------------------------------

def _setup_console():
    for stream in (sys.stdout, sys.stderr):
        try:
            if stream is not None and hasattr(stream, "reconfigure"):
                stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass


def say(message=""):
    try:
        print(message, flush=True)
    except Exception:
        pass


def log_to_file(message):
    try:
        from src.core import paths

        log_dir = paths.logs_dir()
        path = os.path.join(log_dir, "setup.log")
        with open(path, "a", encoding="utf-8") as f:
            stamp = time.strftime("%Y-%m-%d %H:%M:%S")
            f.write("[%s] %s\n" % (stamp, message))
    except Exception:
        pass


def fail(message, code=1):
    say("")
    say("[ОШИБКА] " + message)
    log_to_file("ОШИБКА: " + message)
    say("")
    return code


def _creation_flags():
    if os.name == "nt":
        return CREATE_NO_WINDOW
    return 0


def run(cmd, timeout=120, capture=True):
    """Запускает команду. Возвращает (код, вывод)."""
    kwargs = {
        "cwd": APP_DIR,
        "stdin": subprocess.DEVNULL,
    }
    if capture:
        kwargs["stdout"] = subprocess.PIPE
        kwargs["stderr"] = subprocess.STDOUT
        kwargs["universal_newlines"] = True
        kwargs["encoding"] = "utf-8"
        kwargs["errors"] = "replace"
    if os.name == "nt":
        kwargs["creationflags"] = _creation_flags()
    try:
        proc = subprocess.Popen(cmd, **kwargs)
        if capture:
            out, _ = proc.communicate(timeout=timeout)
            return proc.returncode, out or ""
        return proc.wait(timeout=timeout), ""
    except subprocess.TimeoutExpired:
        try:
            proc.kill()
        except Exception:
            pass
        return 124, "Превышено время ожидания"
    except (OSError, ValueError) as exc:
        return 127, str(exc)


def python_version(exe):
    """Версия Python (major, minor, micro) или None, если запустить нельзя."""
    code, out = run(
        [
            exe,
            "-c",
            "import sys; print('%d.%d.%d' % sys.version_info[:3])",
        ],
        timeout=60,
    )
    if code != 0:
        return None
    text = (out or "").strip().splitlines()
    if not text:
        return None
    try:
        parts = [int(p) for p in text[-1].strip().split(".")[:3]]
    except (TypeError, ValueError):
        return None
    while len(parts) < 3:
        parts.append(0)
    return tuple(parts)


def version_text(version):
    if not version:
        return "неизвестно"
    return "%d.%d.%d" % version


def _same_path(a, b):
    try:
        return os.path.normcase(os.path.abspath(a)) == os.path.normcase(
            os.path.abspath(b)
        )
    except (OSError, ValueError):
        return False


def _is_store_stub(path):
    return "windowsapps" in (path or "").lower()


# --------------------------------------------------------------------------
# Поиск системного Python
# --------------------------------------------------------------------------

def _py_launcher_python():
    launcher = shutil.which("py")
    if not launcher:
        return None
    code, out = run(
        [launcher, "-3", "-c", "import sys; print(sys.executable)"],
        timeout=60,
    )
    if code != 0:
        return None
    lines = (out or "").strip().splitlines()
    return lines[-1].strip() if lines else None


def _common_python_paths():
    patterns = []
    local = os.environ.get("LOCALAPPDATA")
    if local:
        patterns.append(os.path.join(local, "Programs", "Python", "Python3*", "python.exe"))
    for env in ("PROGRAMFILES", "PROGRAMFILES(X86)"):
        base = os.environ.get(env)
        if base:
            patterns.append(os.path.join(base, "Python3*", "python.exe"))
    patterns.append(os.path.join(os.environ.get("SystemDrive", "C:") + os.sep, "Python3*", "python.exe"))

    found = []
    for pattern in patterns:
        found.extend(glob.glob(pattern))
    # Более новые версии — первыми.
    found.sort(reverse=True)
    return found


def _base_from_venv():
    if getattr(sys, "base_prefix", sys.prefix) == sys.prefix:
        return None
    candidate = os.path.join(sys.base_prefix, "python.exe")
    if os.path.isfile(candidate):
        return candidate
    return None


def find_base_python():
    """Возвращает (путь, версия) подходящего системного Python или (None, best)."""
    candidates = []
    for item in (
        _base_from_venv(),
        _py_launcher_python(),
        shutil.which("python"),
        shutil.which("python3"),
        sys.executable,
    ):
        if item:
            candidates.append(item)
    candidates.extend(_common_python_paths())

    seen = set()
    best = None

    for exe in candidates:
        if not exe or not os.path.isfile(exe):
            continue
        if _is_store_stub(exe):
            continue
        key = os.path.normcase(os.path.abspath(exe))
        if key in seen:
            continue
        seen.add(key)

        version = python_version(exe)
        if version is None:
            continue
        if best is None or version > best:
            best = version
        if version >= MIN_PYTHON:
            return exe, version

    return None, best


def _which_python_hint():
    lines = ["Не найден Python %d.%d или новее." % MIN_PYTHON]
    lines.append("")
    lines.append("Установите Python с https://www.python.org/downloads/windows/")
    lines.append("При установке обязательно отметьте:")
    lines.append('  [x] Add python.exe to PATH')
    lines.append('  [x] tcl/tk and IDLE  (нужно для интерфейса)')
    lines.append("")
    lines.append("После установки запустите start.bat заново.")
    return "\n".join(lines)


# --------------------------------------------------------------------------
# Зависимости
# --------------------------------------------------------------------------

def _read_requirements():
    try:
        with open(REQUIREMENTS_PATH, "r", encoding="utf-8") as f:
            lines = []
            for line in f:
                line = line.strip()
                if line and not line.startswith("#"):
                    lines.append(line)
        return lines
    except OSError:
        return []


def requirements_signature():
    content = "\n".join(_read_requirements())
    payload = "|".join(
        [
            str(MARKER_VERSION),
            content,
            ",".join(REQUIRED_PACKAGES),
            ",".join(OPTIONAL_PACKAGES),
        ]
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _read_marker():
    try:
        with open(MARKER_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _write_marker(mode):
    data = {
        "marker_version": MARKER_VERSION,
        "requirements_hash": requirements_signature(),
        "python": version_text(python_version(VENV_PY)),
        "mode": mode,
        "installed_at": time.strftime("%Y-%m-%d %H:%M:%S"),
    }
    try:
        with open(MARKER_PATH, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
    except OSError:
        pass


def _venv_python_ok():
    return os.path.isfile(VENV_PY) and python_version(VENV_PY) is not None


def _marker_ok():
    marker = _read_marker()
    return (
        marker.get("marker_version") == MARKER_VERSION
        and marker.get("requirements_hash") == requirements_signature()
        and marker.get("python") == version_text(python_version(VENV_PY))
    )


def _imports_ok():
    code = (
        "import tkinter, %s" % ", ".join(REQUIRED_IMPORTS)
    )
    code, _ = run([VENV_PY, "-c", code], timeout=120)
    return code == 0


def _optional_status():
    status = {}
    for module, _desc in OPTIONAL_IMPORTS:
        code, _ = run(
            [VENV_PY, "-c", "import %s" % module],
            timeout=120,
        )
        status[module] = code == 0
    return status


def _rmtree(path):
    def _onerror(func, target, _exc_info):
        try:
            os.chmod(target, 0o700)
            func(target)
        except Exception:
            pass

    if os.path.isdir(path):
        shutil.rmtree(path, onerror=_onerror)


def _dispose_venv():
    """Удаляет .venv; если файлы заняты запущенным Python — переименовывает.

    Windows не даёт удалить python.exe работающего процесса. Переименование
    папки освобождает путь .venv, а старое содержимое удаляется при следующем
    запуске, когда процесс уже завершён.
    """
    if not os.path.isdir(VENV_DIR):
        return True

    _rmtree(VENV_DIR)
    if not os.path.isdir(VENV_DIR):
        return True

    trash = "%s.old-%s-%d" % (VENV_DIR, time.strftime("%Y%m%d-%H%M%S"), os.getpid())
    try:
        os.rename(VENV_DIR, trash)
    except OSError as exc:
        log_to_file("Не удалось переименовать .venv: %r" % (exc,))
        return False

    # Обычно удалить сразу нельзя (файлы заняты) — попробуем, не настаивая.
    _rmtree(trash)
    if os.path.isdir(trash):
        say("Старое окружение будет удалено при следующем запуске.")
    return not os.path.isdir(VENV_DIR)


def _cleanup_old_venvs():
    for path in glob.glob(VENV_DIR + ".old-*"):
        if os.path.isdir(path):
            _rmtree(path)


def create_venv(base_exe):
    say("Создаю виртуальное окружение .venv …")
    log_to_file("Создание .venv через %s" % base_exe)
    code, out = run([base_exe, "-m", "venv", VENV_DIR], timeout=600)
    if code != 0 or not os.path.isfile(VENV_PY):
        return False
    if python_version(VENV_PY) is None:
        return False

    code, _ = run([VENV_PY, "-m", "pip", "--version"], timeout=120)
    if code != 0:
        say("Восстанавливаю pip (ensurepip) …")
        run([VENV_PY, "-m", "ensurepip", "--upgrade"], timeout=300)
    return True


def _pip(args, timeout=1800):
    cmd = [
        VENV_PY,
        "-m",
        "pip",
        "install",
        "--disable-pip-version-check",
        "--no-input",
    ] + args
    return run(cmd, timeout=timeout, capture=False)


def install_dependencies():
    """Устанавливает зависимости. Возвращает (успех, режим)."""
    say("Обновляю pip …")
    code, _ = _pip(["--upgrade", "pip", "setuptools", "wheel"], timeout=600)
    if code != 0:
        say("  (обновить pip не удалось — продолжаю с текущей версией)")

    requirements = _read_requirements()
    if requirements:
        say("Устанавливаю зависимости из requirements.txt …")
        code, _ = _pip(["-r", REQUIREMENTS_PATH])
        if code == 0:
            return True, "full"
        say("")
        say("[ВНИМАНИЕ] Не все зависимости установились.")
        say("Пробую установить обязательный минимум по отдельности …")
    else:
        say("[ВНИМАНИЕ] requirements.txt не найден — ставлю встроенный список.")
        say("Устанавливаю обязательный минимум …")
        code, _ = _pip(REQUIRED_PACKAGES)

    if code != 0:
        for package in REQUIRED_PACKAGES:
            say("  · %s" % package)
            _pip([package], timeout=900)
        _pip(REQUIRED_PACKAGES)

    say("Устанавливаю необязательные компоненты (трей и OCR) …")
    for package in OPTIONAL_PACKAGES:
        say("  · %s" % package)
        code, _ = _pip([package], timeout=900)
        if code != 0:
            say("    (пропущено — приложение сможет работать без него)")

    return True, "partial"


def setup_environment(force=False, recreate=False):
    """Готовит .venv. Возвращает код выхода (0 — успех)."""
    _cleanup_old_venvs()

    if recreate and os.path.isdir(VENV_DIR):
        say("Удаляю старое окружение .venv …")
        if not _dispose_venv():
            return fail(
                "Не удалось освободить папку .venv. Закройте ScreenShoter и "
                "запустите setup.bat от имени администратора."
            )

    if not _venv_python_ok():
        if os.path.isdir(VENV_DIR):
            say("Окружение .venv повреждено — пересоздаю.")
            if not _dispose_venv():
                return fail(
                    "Не удалось удалить повреждённое окружение .venv. "
                    "Закройте ScreenShoter и запустите setup.bat заново."
                )

        base_exe, found_version = find_base_python()
        if not base_exe:
            message = _which_python_hint()
            if found_version:
                message = (
                    "Найден Python %s, но нужен %d.%d или новее.\n\n%s"
                    % (
                        version_text(found_version),
                        MIN_PYTHON[0],
                        MIN_PYTHON[1],
                        message,
                    )
                )
            return fail(message)

        say("Использую Python %s: %s" % (version_text(found_version), base_exe))
        if not create_venv(base_exe):
            return fail(
                "Не удалось создать .venv.\n"
                "Проверьте права на запись в папку программы и свободное место "
                "на диске, затем запустите setup.bat."
            )

    # Проверяем, что в базовом Python есть Tcl/Tk (без него не будет окна).
    code, _ = run([VENV_PY, "-c", "import tkinter"], timeout=120)
    if code != 0:
        return fail(
            "В Python отсутствует tkinter (Tcl/Tk).\n\n"
            "Переустановите Python с python.org и отметьте компонент "
            '"tcl/tk and IDLE".'
        )

    if not force and _marker_ok() and _imports_ok():
        say("Окружение уже готово: Python %s." % version_text(python_version(VENV_PY)))
        return 0

    say("Устанавливаю зависимости (это может занять несколько минут) …")
    ok, mode = install_dependencies()
    if not ok:
        return fail(
            "Не удалось установить обязательные зависимости.\n"
            "Проверьте подключение к интернету и запустите setup.bat заново."
        )

    if not _imports_ok():
        return fail(
            "Зависимости установлены, но не импортируются.\n"
            "Попробуйте удалить папку .venv и запустить setup.bat заново."
        )

    _write_marker(mode)

    optional = _optional_status()
    missing = [
        desc for module, desc in OPTIONAL_IMPORTS
        if not optional.get(module)
    ]
    if missing:
        say("")
        say("Недоступны необязательные функции: %s." % ", ".join(sorted(set(missing))))
        say("Снимки экрана и редактирование работают и без них.")

    return 0


# --------------------------------------------------------------------------
# Диагностика
# --------------------------------------------------------------------------

def print_check():
    say("ScreenShoter — проверка окружения")
    say("Папка программы: %s" % APP_DIR)
    say("Версия запускающего Python: %s" % version_text(sys.version_info[:3]))

    base_exe, base_version = find_base_python()
    if base_exe:
        say("Системный Python: %s (%s)" % (base_exe, version_text(base_version)))
    else:
        say("Системный Python %d.%d+: не найден" % MIN_PYTHON)
        if base_version:
            say("  найдена только версия %s" % version_text(base_version))

    if _venv_python_ok():
        say("Окружение .venv: %s" % version_text(python_version(VENV_PY)))
        say("Зависимости: %s" % ("готовы" if _imports_ok() else "ТРЕБУЮТ УСТАНОВКИ"))
        say("Метка установки: %s" % ("актуальна" if _marker_ok() else "устарела"))
        optional = _optional_status()
        for module, desc in OPTIONAL_IMPORTS:
            say("  %-12s %s" % (module, "есть" if optional.get(module) else "нет (%s)" % desc))
    else:
        say("Окружение .venv: не создано")

    try:
        from src.core import paths

        say("Данные приложения: %s" % paths.data_dir())
        say("Логи: %s" % paths.logs_dir())
        say("Папка снимков: %s" % paths.default_save_dir())
    except Exception as exc:
        say("Не удалось определить пути: %r" % (exc,))

    if not os.path.isfile(MAIN_PATH):
        say("src/main.py не найден!")
        return 1
    return 0


# --------------------------------------------------------------------------
# Запуск
# --------------------------------------------------------------------------

def launch(console=False):
    exe = VENV_PY if console else VENV_PYW
    if not os.path.isfile(exe):
        exe = VENV_PY

    cmd = [exe, "-m", "src.main"]
    say("Запускаю ScreenShoter …")
    log_to_file("Запуск: %s" % " ".join(cmd))

    if console:
        code, _ = run(cmd, timeout=None, capture=False)
        return code

    flags = 0
    if os.name == "nt":
        flags = DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
    try:
        subprocess.Popen(
            cmd,
            cwd=APP_DIR,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=flags,
            close_fds=True,
        )
    except OSError as exc:
        return fail("Не удалось запустить приложение: %s" % exc)
    return 0


def parse_args(argv):
    options = {
        "setup_only": False,
        "check": False,
        "console": False,
        "recreate": False,
        "force": False,
    }
    aliases = {
        "--setup-only": "setup_only",
        "--setup": "setup_only",
        "--check": "check",
        "--console": "console",
        "--recreate": "recreate",
        "--force": "force",
    }
    for arg in argv:
        key = arg.lower()
        if key in ("-h", "--help", "/?"):
            say(__doc__)
            raise SystemExit(0)
        if key in aliases:
            options[aliases[key]] = True
        else:
            say("Неизвестный параметр: %s" % arg)
            raise SystemExit(2)
    return options


def _running_from_venv():
    return _same_path(sys.prefix, VENV_DIR) or _same_path(sys.executable, VENV_PY)


def _reexec_for_recreate(argv):
    """Перезапускает bootstrap системным Python, чтобы можно было удалить .venv."""
    if not _running_from_venv():
        return None
    base_exe, _version = find_base_python()
    if not base_exe or _same_path(base_exe, sys.executable):
        return None
    command = [base_exe, os.path.abspath(__file__)] + list(argv)
    say("Перезапускаю подготовку системным Python: %s" % base_exe)
    try:
        return subprocess.call(command, cwd=APP_DIR)
    except OSError as exc:
        return fail("Не удалось перезапустить scripts/bootstrap.py: %s" % exc)


def main(argv=None):
    _setup_console()
    args = argv if argv is not None else sys.argv[1:]
    options = parse_args(args)

    if options["check"]:
        return print_check()

    if options["recreate"]:
        code = _reexec_for_recreate(args)
        if code is not None:
            return code

    say("=" * 58)
    say(" ScreenShoter — подготовка к запуску")
    say("=" * 58)

    code = setup_environment(
        force=options["force"],
        recreate=options["recreate"],
    )
    if code != 0:
        return code

    if options["setup_only"]:
        say("")
        say("Готово. Теперь можно запускать start.bat.")
        log_to_file("Подготовка завершена успешно")
        return 0

    return launch(console=options["console"])


if __name__ == "__main__":
    sys.exit(main())
