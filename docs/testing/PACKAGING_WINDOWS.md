# Packaged application on Windows (M9 slice 5; ADR-001 condition 2)

The Windows half of the packaging prototype. The macOS half, the recipes and the reasons for PyInstaller are in `PACKAGING_PROTOTYPE_MACOS.md`.

## How it is built and checked
`.github/workflows/package.yml` runs on a clean GitHub Actions machine (`windows-latest`) at every push to `main`:

1. The locked Python environment with the `packaging` group; R 4.5.2 with the packages of `r-runtime/renv.lock`.
2. Both PyInstaller recipes (`packaging/pyinstaller/pyr-stateplot.spec` and `frozen-smoke.spec`).
3. `recipe.py` compares every data file in both packages with the repository by checksum.
4. The packaged program `PyR stateplot\pyr-stateplot.exe --check-environment`.
5. The frozen smoke test, then the same script from the checkout; the two results files must be byte-identical.

Nothing built there is uploaded or shared (`docs/release/LICENCE_CHECKLIST.md`).

## First run: 2026-12-22, GitHub Actions run 51030460911, commit `925492b`

| Check | Result |
|---|---|
| Both packages build | **Pass** |
| Data files against the repository | **Pass**, 75 of 75 in both packages |
| `--check-environment` of the packaged program | **Pass**: Python 3.13.15; 7 R scripts, database version 9; R 4.5.2 with jsonlite 2.0.0, found on `PATH`; PySide6 6.12.0. The windowed program printed its report when started from a shell |
| Frozen smoke test | **Pass**, all 59 checks: every R script, Dunnett, graphs in four formats, a figure with an arrow, eight reports, an archive opened again |
| Reference one-way ANOVA in the package | F = 61.00000000000003, p = 6.241373738222676e-08, df 2 and 15. macOS gave the same F and p = 6.241373738222665e-08; the difference is within the recorded tolerance of 1e-12 |
| Stored numbers of the package and of the checkout on the same machine | **Identical** |

The macOS job of the same run was first cancelled by GitHub for lack of machines; rerun on the same commit (job 157565402615) it passed the same checks: 75 of 75 files, environment check, frozen smoke test 59 of 59, numbers identical to its checkout.

## What this does not show
- The window of the packaged program was not opened or driven; the GUI tests run unfrozen (`tests/ui`).
- R was found on `PATH`, where the build machine put it. Finding R in the standard Windows folders, from the Start menu and without `PATH`, is not shown.
- No installer and no signature: Windows SmartScreen would warn. Both need the owner's Windows signing arrangement.
- A GitHub machine has development tools installed; it is not a clean user's computer.
- The smoke test uses the synthetic reference data, as a packaging check, not as scientific validation.
- The checks of the licence list on Windows (`LICENCE_CHECKLIST.md`, step 6) were not done.
