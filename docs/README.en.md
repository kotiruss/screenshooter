# ScreenShoter

[Русская версия](../README.md)

A Windows screenshot tool with region selection, annotation (pen, line, arrow,
rectangle, ellipse, text, blur, eraser), PNG/JPEG export, clipboard copy and
optional OCR powered by Tesseract.

![License: MIT](https://img.shields.io/badge/license-MIT-00d4aa.svg)
![Platform: Windows 10/11](https://img.shields.io/badge/platform-Windows%2010%2F11-0a84ff.svg)
![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-ffd60a.svg)

## Features

- Capture the whole virtual desktop or a selected region, including multiple
  monitors with different DPI scaling.
- Annotate before saving: pen, line, arrow, rectangle, ellipse, text, blur,
  eraser, palette, stroke width and undo.
- Move, resize and re-edit existing annotations.
- Save as PNG or JPEG with a configurable filename template and auto-save.
- Copy the result to the clipboard.
- OCR for Russian and English text on screen.
- System tray integration, global hotkeys and a single-instance guard.
- Portable layout: settings and logs live next to the app or in `%APPDATA%`.

## Requirements

- Windows 10 or 11 (64-bit).
- Python 3.11–3.13 (3.12 recommended).
- Internet access on first launch. Dependencies are installed into a local
  `.venv`; the system Python is not modified.
- OCR is optional. Use the bundled `tessdata` pack (included in release builds)
  or a system-wide Tesseract 5.x installation.

## Quick start

1. Install Python from <https://www.python.org/downloads/windows/> and enable:
   - **Add python.exe to PATH**
   - **tcl/tk and IDLE**
2. Double-click **`start.bat`**.

On first launch the bootstrap script locates a suitable Python, creates
`.venv`, installs the pinned dependencies from `requirements.txt`, caches the
result and starts the app without a console window. The first launch may take a
few minutes.

### Command-line options

```bat
start.bat --check          :: print environment status and exit
start.bat --setup-only     :: prepare the environment only
start.bat --recreate       :: delete .venv and recreate it
start.bat --force          :: reinstall dependencies
start.bat --console        :: run with a console for diagnostics
```

## Data locations

- Screenshots: `%USERPROFILE%\Pictures\ScreenShoter` (configurable).
- Settings: `config.json` next to the app.
- Logs: `logs\session_*.log` next to the app.
- If the application folder is read-only (for example, `Program Files`), data
  moves to `%APPDATA%\ScreenShoter`. Set `SCREENSHOTER_DATA_DIR` to override it.

The application sends no data over the network and collects no telemetry.

## Hotkeys

- **PrintScreen** — select a screen region.
- **ESC** — cancel selection.
- **Ctrl+Z** — undo the last stroke.
- **Delete** — delete the selected annotation.
- **Ctrl+S** in Settings — save.
- OCR: select a region and press the OCR button on the toolbar.

## OCR

Tesseract is discovered automatically from `tessdata\tesseract\tesseract.exe`,
`TESSERACT_CMD`, `PATH`, or the standard installation folders. Language data
for English and Russian is loaded from `tessdata\eng.traineddata` and
`tessdata\rus.traineddata`. Without the pack the app still works, but OCR is
disabled.

The `tessdata/` folder is intentionally not stored in git: it is about 800 MB.
Release builds may bundle it.

## Building

```bat
py -3 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt -r requirements-dev.txt
.venv\Scripts\python.exe -m pytest
.venv\Scripts\ruff.exe check .
```

Portable build (PyInstaller, one-folder):

```powershell
.\packaging\build_portable.ps1
```

To bundle OCR as well:

```powershell
.\packaging\build_portable.ps1 -WithOcr
```

A system Tesseract installation can be used instead of a local `tessdata` pack:

```powershell
.\packaging\build_portable.ps1 -WithOcr -TesseractDir "C:\Program Files\Tesseract-OCR"
```

`-SkipTests` skips the test run (used in CI after tests already passed).

An Inno Setup template is available at `packaging\installer.iss`.

## Project layout

```text
src/main.py             entry point, main window, tray
src/version.py          application version
src/core/               paths, settings, logging, screen capture, hotkeys
src/overlay/            selection overlay and annotation editor
scripts/bootstrap.py    Python discovery, .venv, dependency installation
scripts/                development helper scripts
launcher/               version and update launcher
docs/                   project documentation
tests/                  pytest suite
packaging/              PyInstaller and Inno Setup
```

## Troubleshooting

**"Python 3.11 or newer was not found"**
Install Python from python.org with "Add python.exe to PATH" enabled, then run
`setup.bat`.

**"tkinter is missing"**
Reinstall Python with the "tcl/tk and IDLE" component.

**Dependencies fail to install**
Check your connection and rerun `setup.bat`. See `logs\setup.log`. The app still
starts without the optional packages (tray and OCR).

**The app closes immediately**
Run `start.bat --console` to see the error; logs are in `logs`.

**Antivirus blocks the .bat file**
Allow the application folder or inspect and run `start.bat` manually. Signed
installers are not available yet.

## Limitations

- Windows only.
- The UI is currently Russian-only.
- Launching a second instance terminates the previous one.
- There is no auto-update; download new releases manually.

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md). For security issues, follow
[SECURITY.md](SECURITY.md).

## License

MIT — see [LICENSE](../LICENSE). Third-party components are listed in
[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
