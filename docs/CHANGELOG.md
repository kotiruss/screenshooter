# Changelog

All notable changes to this project are documented in this file.
The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/)
and this project follows [Semantic Versioning](https://semver.org/).

## [Unreleased]

### Changed

- Application modules moved from the project root into the `src` package
  (`src/main.py`, `src/core/`, `src/overlay/`); launch via `python -m src.main`.
- Launcher script moved to `scripts/bootstrap.py`; `start.bat` and the launcher
  config updated, so the project root contains no Python modules.
- Documentation moved to `docs/`; the root keeps only `AGENTS.md`, `README.md`
  and `LICENSE`. README links, packaging and tests updated accordingly.
- Bootstrap, tests, packaging and documentation updated for the new layout.

## [1.0.0] — 2026-12-01

First public release.

### Added

- Region capture with a full-screen overlay, multi-monitor and DPI support.
- Annotation tools: pen, line, arrow, rectangle, ellipse, text, blur, eraser.
- Move, resize, edit and delete annotations; undo with `Ctrl+Z`.
- PNG/JPEG saving with a configurable filename template and collision-safe names.
- Clipboard copy of the captured image.
- Optional OCR (Russian + English) via Tesseract.
- System tray, global hotkeys and single-instance handling.
- Portable data layout with automatic fallback to `%APPDATA%\ScreenShoter`.
- `start.bat` / `setup.bat` bootstrap that creates a local `.venv`.
- Automated tests, ruff configuration and GitHub Actions CI.
- PyInstaller portable build and an Inno Setup installer template.
- MIT license and third-party notices.

### Known limitations

- Windows-only.
- Russian-only user interface.
- A second launch terminates the running instance.
- No automatic updates.
