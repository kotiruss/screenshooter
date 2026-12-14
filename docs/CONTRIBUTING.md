# Contributing

Thanks for taking the time to improve ScreenShoter.

## Development setup

```bat
py -3 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt -r requirements-dev.txt
```

Run the application with a console:

```bat
.venv\Scripts\python.exe -m src.main
```

## Checks

```bat
.venv\Scripts\python.exe -m pytest
.venv\Scripts\ruff.exe check .
```

CI runs the same checks on Windows for Python 3.11–3.13.

## Code style

- Python 3.11+, standard library first.
- Keep modules importable without optional dependencies (`pystray`, OpenCV,
  pytesseract). Optional imports must stay lazy and guarded.
- All user-facing strings are currently Russian; keep new UI text consistent.
- Preserve the portable data-directory behaviour in `src/core/paths.py`.
- Never write secrets or machine-specific absolute paths into the repository.

## Pull requests

1. Fork the repository and create a topic branch.
2. Add or update tests for behavioural changes.
3. Keep the diff focused; avoid unrelated formatting churn.
4. Describe the change, how it was tested, and any Windows version/DPI
   configuration used.
5. Update `CHANGELOG.md` under the `Unreleased` section when appropriate.

## Release checklist

1. Bump `src/version.py` and `pyproject.toml` to the same version.
2. Update `CHANGELOG.md`.
3. Run tests, ruff and a manual smoke test (capture, annotate, OCR, tray).
4. Build with `packaging\build_portable.ps1 -WithOcr`.
5. Tag the commit (`vX.Y.Z`) and attach the archive to the GitHub release.

## Reporting bugs

Use the issue template and include:

- Windows version and display scaling;
- Python version;
- steps to reproduce;
- relevant lines from `logs\session_*.log` (remove personal paths).
