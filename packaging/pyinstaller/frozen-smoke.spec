# PyInstaller recipe for the frozen functional smoke test (M0 packaging prototype).
#
#   uv run --group packaging pyinstaller --noconfirm \
#       --distpath .build-tools/dist --workpath .build-tools/build \
#       packaging/pyinstaller/frozen-smoke.spec
#   .build-tools/dist/frozen-smoke/frozen-smoke <empty folder> \
#       prototype_data/reference_groups.csv prototype_data/reference_groups_expected.json results.json
#
# A console program with the same contents as pyr-stateplot.spec (both use recipe.py), plus
# the test fixture that builds the reference project. Never shipped.
# ruff: noqa
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_submodules, copy_metadata

sys.path.insert(0, SPECPATH)
import recipe

analysis = Analysis(
    [str(Path(SPECPATH) / "frozen_smoke.py")],
    pathex=[str(recipe.SRC), str(recipe.ROOT)],
    datas=recipe.data_files() + copy_metadata("PySide6_Essentials"),
    hiddenimports=recipe.hidden_imports(collect_submodules),
    excludes=recipe.EXCLUDES,
    noarchive=False,
)
pyz = PYZ(analysis.pure)
exe = EXE(pyz, analysis.scripts, [], exclude_binaries=True, name="frozen-smoke", console=True)
COLLECT(exe, analysis.binaries, analysis.datas, name="frozen-smoke")
