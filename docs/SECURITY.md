# Security policy

## Supported versions

Security fixes are provided for the latest released minor version.

## Reporting a vulnerability

Please **do not** open a public issue for security problems.

Use GitHub's private vulnerability reporting (Security → Report a
vulnerability) or contact the maintainer listed in `pyproject.toml`.

Include:

- affected version (see `src/version.py`);
- Windows version;
- a description of the impact and reproduction steps;
- any suggested fix.

You can expect an acknowledgement within 7 days and a status update within
30 days.

## Scope

ScreenShoter captures the screen, registers global hotkeys and writes to the
clipboard. It does not use the network at runtime and does not collect
telemetry. Reports about unintended data exposure, privilege issues, unsafe
file handling, or supply-chain risks in the bootstrap installer are in scope.
