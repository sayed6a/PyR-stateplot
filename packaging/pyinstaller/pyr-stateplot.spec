# PyInstaller recipe for the M0 packaging prototype (ADR-001 condition 2).
#
#   uv run --group packaging pyinstaller --noconfirm \
#       --distpath .build-tools/dist --workpath .build-tools/build \
#       packaging/pyinstaller/pyr-stateplot.spec
#   uv run python packaging/pyinstaller/recipe.py ".build-tools/dist/PyR stateplot.app"
#
# Builds a macOS .app (or a folder with an .exe on Windows). Not signed with a developer
# identity: PyInstaller signs ad hoc on macOS, which is enough to run locally only.
# ruff: noqa
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_submodules, copy_metadata

sys.path.insert(0, SPECPATH)
import recipe

analysis = Analysis(
    [str(Path(SPECPATH) / "launch.py")],
    pathex=[str(recipe.SRC)],
    # importlib.metadata reads the installed Qt binding version (--check-environment).
    datas=recipe.data_files() + copy_metadata("PySide6_Essentials"),
    hiddenimports=recipe.hidden_imports(collect_submodules),
    excludes=recipe.EXCLUDES,
    noarchive=False,
)
pyz = PYZ(analysis.pure)
exe = EXE(
    pyz,
    analysis.scripts,
    [],
    exclude_binaries=True,
    name="pyr-stateplot",
    console=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
collected = COLLECT(exe, analysis.binaries, analysis.datas, name="PyR stateplot")

if sys.platform == "darwin":
    app = BUNDLE(
        collected,
        name="PyR stateplot.app",
        icon=str(recipe.ROOT / "apps/desktop_tauri_spike/src-tauri/icons/icon.icns"),
        # A placeholder identifier for the prototype; the release identifier is still to choose.
        bundle_identifier="local.pyrstateplot.prototype",
        version=recipe.version(),
        info_plist={
            "CFBundleShortVersionString": recipe.version(),
            "NSHighResolutionCapable": True,
            "NSHumanReadableCopyright": "Copyright (C) 2026 Sayed Abdullah and PyR stateplot "
            "contributors. GPL-3.0-or-later.",
        },
    )
