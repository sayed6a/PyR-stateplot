# Licences of development tools

None of these is part of the program, except PyInstaller's start-up program (see `THIRD_PARTY_NOTICES.md`). Licences are as declared by each package and were not reviewed.

## Tests, checks and validation

| Package | Version | Declared licence |
|---|---|---|
| SciPy | 1.18.1 | BSD-3-Clause |
| pandas | 3.1.1 | BSD-3-Clause |
| pytest | 9.2.0 | MIT |
| pytest-cov | 7.1.0 | MIT |
| coverage | 7.17.3 | Apache-2.0 |
| pluggy | 1.7.0 | MIT |
| iniconfig | 2.3.1 | MIT |
| Pygments | 2.21.0 | BSD-2-Clause |
| Ruff | 0.16.8 | MIT |

## Packaging tools (M0 prototype, optional `packaging` group, not distributed)

Added on 2026-12-11 with the owner's approval (`uv.lock` SHA-256 afterwards `0ff6cde833a52effb043c104fa24d3580394643b1ff1cd135a6b7a04f430a748`). Installed only with `uv sync --group packaging` or `uv run --group packaging`. Declared values only; not reviewed.

| Package | Version | Declared licence | Role |
|---|---|---|---|
| PyInstaller | 6.22.3 | GPLv2-or-later with a special exception for the bootloader | builds the app; its bootloader is **copied into** every built app |
| pyinstaller-hooks-contrib | 2026.11 | Apache-2.0 or GPL-2.0 (classifiers) | build-time hooks |
| altgraph | 0.17.5 | MIT | build time (macOS) |
| macholib | 1.16.4 | MIT | build time (macOS) |
| setuptools | 84.2.1 | MIT | build time |
| pefile, pywin32-ctypes | 2024.8.26, 0.2.3 | in `uv.lock` for Windows only; not installed here | build time (Windows) |

## P7 Tauri comparison spike (development only, not distributed)

Everything below is used only by `apps/desktop_tauri_spike`. It is installed in Git-ignored folders of the project and is not part of the Python application. Licences are as declared by each package (from `cargo metadata` and each npm `package.json`). Not reviewed.

| Component | Version | Declared licence | Role |
|---|---|---|---|
| Rust toolchain (rustc, cargo, rust-std) | 1.100.1 | MIT OR Apache-2.0 | build tool, in `.toolchain/rust` |
| tauri / tauri-build / tauri-plugin-dialog | 2.13.0 / 2.8.0 / 2.9.0 | Apache-2.0 OR MIT | window host (in the app) / build |
| serde / serde_json | 1.0.230 / 1.0.157 | MIT OR Apache-2.0 | in the app |
| Other Rust crates resolved for macOS | 218 | MIT, Apache-2.0, BSD, Zlib, Unicode-3.0, Unlicense or CC0 variants; **5 MPL-2.0**: cssparser, cssparser-macros, dtoa-short, option-ext, selectors | build and/or app; which end up in the binary was not checked |
| react, react-dom (and scheduler) | 19.3.1 | MIT | in the app's web page |
| @tauri-apps/api | 2.13.0 | Apache-2.0 OR MIT | in the app's web page |
| Other npm packages (build tools: Vite, TypeScript, Tauri CLI, …) | 83 entries in `package-lock.json`, some for other platforms only | MIT, Apache-2.0, ISC, BSD-3-Clause; **MPL-2.0**: lightningcss (CSS tool used by Vite at build time) | development only |
| System WebKit (WKWebView) | part of macOS | Apple system component | not bundled |

No GPL licence was found among them. MPL-2.0 is a file-level copyleft: distributing a binary that contains MPL code requires making those files' source available. That needs review before any distribution.
