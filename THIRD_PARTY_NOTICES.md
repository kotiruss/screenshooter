# Third-party notices

ScreenShoter is distributed under the MIT License (see `LICENSE`). It uses the
following third-party components. Full license texts are shipped with release
archives in the `licenses/` folder and are also available from the upstream
projects linked below.

## Runtime dependencies

| Component | Version | License | Copyright / source |
| --- | --- | --- | --- |
| [customtkinter](https://github.com/TomSchimansky/CustomTkinter) | 6.0.0 | MIT | Copyright (c) 2023 Tom Schimansky |
| [darkdetect](https://github.com/albertosottile/darkdetect) | 0.8.0 | BSD-3-Clause | Copyright (c) 2019 Alberto Sottile |
| [packaging](https://github.com/pypa/packaging) | 26.4 | Apache-2.0 OR BSD-2-Clause | Python Packaging Authority |
| [Pillow](https://python-pillow.org/) | 13.0.0 | MIT-CMU (HPND) | Copyright (c) 2010 by Jeffrey A. Clark and contributors |
| [mss](https://github.com/BoboTiG/python-mss) | 10.2.0 | MIT | Copyright (c) 2013-2026 Mickaël "Tiger-222" Schoentgen |
| [pystray](https://github.com/moses-palmer/pystray) | 0.19.5 | **LGPL-3.0** | Copyright (c) 2015-2023 Moses Palmér |
| [six](https://github.com/benjaminp/six) | 1.17.0 | MIT | Copyright (c) 2010-2024 Benjamin Peterson |
| [numpy](https://numpy.org/) | 2.4.6 | BSD-3-Clause | Copyright (c) 2005-2026 NumPy Developers |
| [opencv-python](https://github.com/opencv/opencv-python) | 5.1.0.95 | Apache-2.0 | Copyright (c) 2012-2026 OpenCV team |
| [pytesseract](https://github.com/madmaze/pytesseract) | 0.3.13 | Apache-2.0 | Copyright (c) 2014-2026 Samuel Hoffstaetter and contributors |

### Note on pystray (LGPL-3.0)

`pystray` is used as an unmodified, dynamically imported library and is not
statically linked into ScreenShoter's own code. If you redistribute a bundled
build, keep `pystray` replaceable (for example, ship the one-folder build) and
include the LGPL-3.0 text. The license is available at
<https://www.gnu.org/licenses/lgpl-3.0.txt>.

## Optional OCR bundle

Release builds may include a portable Tesseract 5.x build and trained data for
English and Russian. These files are optional: without them the application
runs normally and can use a system-wide Tesseract installation.

| Component | License | Copyright / source |
| --- | --- | --- |
| [Tesseract OCR](https://github.com/tesseract-ocr/tesseract) | Apache-2.0 | Copyright (c) 2006-2026 Tesseract OCR authors |
| [tessdata](https://github.com/tesseract-ocr/tessdata) (eng, rus) | Apache-2.0 | Copyright (c) 2006-2026 Tesseract OCR authors |

When redistributing the OCR bundle, keep `tessdata/tesseract/doc/LICENSE` and
the NOTICE file from the Tesseract distribution.

## Build and test tooling (not shipped)

| Component | License |
| --- | --- |
| [pytest](https://pytest.org/) | MIT |
| [ruff](https://docs.astral.sh/ruff/) | MIT |
| [PyInstaller](https://pyinstaller.org/) | GPL-2.0-or-later with a special exception for bundled applications |
| [Inno Setup](https://jrsoftware.org/isinfo.php) | Inno Setup License |

## Python

Bundled builds include the Python runtime, distributed under the Python
Software Foundation License 2.0: <https://docs.python.org/3/license.html>.
