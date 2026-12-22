# Packaging prototype on macOS (M0, ADR-001 condition 2)

- **Date:** 2026-12-11
- **Status:** partial. A working, ad-hoc-signed macOS app was built and tested on the development Mac. It is **not** signed with a developer identity, **not** notarised and **not** tested on a clean machine, so condition 2 has **not** passed.
- **Approval:** the product owner approved the Release 1 scope (starting with M0) and downloading PyInstaller 6.22.3 for this prototype on 2026-12-11.
- **Recipes:** `packaging/pyinstaller/pyr-stateplot.spec` (the app), `packaging/pyinstaller/launch.py` (its entry point), `packaging/pyinstaller/frozen-smoke.spec` and `frozen_smoke.py` (a console build that runs the reference workflow; never shipped).
- **Output:** `.build-tools/` (Git-ignored). Nothing was published or shared.

## Machine and tools
| Item | Value |
|---|---|
| Machine | Apple silicon (arm64), macOS 26.6.2 (25G83), the development Mac, not a clean machine |
| Power | on battery with Low Power Mode on; timings are slower than on mains power and are not benchmarks |
| Python | 3.13.15 (uv-managed), the project's locked environment |
| Packaging tool | PyInstaller 6.22.3 with pyinstaller-hooks-contrib 2026.11, in the optional `packaging` dependency group (`uv run --group packaging ...`) |
| R | 4.5.2 with jsonlite 2.0.0 at `/usr/local/bin/Rscript` (not bundled) |

Why PyInstaller: it is GPL-2.0-or-later with an exception for the bootloader, which fits GPL-3.0-or-later (ADR-015). `pyside6-deploy` pins Nuitka 4.x, which is AGPL-3.0 with a runtime exception; it was not tried. Choosing the release tool is still open (ADR-001 consequences).

## Build
```
uv run --group packaging pyinstaller --noconfirm \
    --distpath .build-tools/dist --workpath .build-tools/build \
    packaging/pyinstaller/pyr-stateplot.spec
```
- Exit 0 in 25–38 s. One warning, which does not apply to macOS: "Library user32 required via ctypes not found".
- One folder app (`onedir`), not one file: a one-file app unpacks itself at every launch.

## Size
| Measure | Value |
|---|---|
| `PyR stateplot.app` | 250 MB, 1,147 files |
| Compressed disk image (`hdiutil create -format UDZO`), as a stand-in for an installer | 104.5 MB |
| pyarrow | 114.0 MB, of which Arrow Flight 23.4 MB, S3 7.6 MB and Substrait 4.6 MB are not used by the application |
| PySide6 (Qt Core, Gui, Widgets, Network, Svg, DBus) | 51.5 MB; QtWebEngine and the other add-ons are absent |
| Python runtime | 14.5 MB |
| Pillow, NumPy, Matplotlib, pydantic-core | 7.2, 7.0, 5.2 and 4.3 MB |

pandas, SciPy, Polars, pytest and the JSON Lines backend (`interfaces`) are excluded and absent. Leaving out the unused Arrow libraries would save about 36 MB. That was not tried: it needs proof that pyarrow still loads without them.

## Checks and results
| Check | Result |
|---|---|
| `--version` from the app's executable | Correct name, version, copyright and GPL notice; 0.28 s |
| `--check-environment` from a terminal | Python 3.13.15, R 4.5.2 with jsonlite 2.0.0, PySide6 6.12.0: all OK (after fix 1 below) |
| `--check-environment` with a Finder-like environment (`env -i PATH=/usr/bin:/bin:/usr/sbin:/sbin HOME=...`) | First build: R **not found** (warning); exit 0. After fix 4: "R 4.5.2 with jsonlite 2.0.0 (found in a standard install location)", path `/usr/local/bin/Rscript`. With a Settings file naming the CRAN framework's Rscript: "(chosen in Settings)" and that path. With a Settings file naming a missing file: ERROR "Rscript not found at /nowhere/Rscript (chosen in Settings)"; no other R is used instead |
| Launch through LaunchServices (`open -n --env PYR_STATEPLOT_DATA_DIR=<scratch folder>`) | The app registers as a foreground app with bundle ID `local.pyrstateplot.prototype`, writes its log to the data folder and stays running. Memory 256 MB |
| Time from `open` to the start-up log line | First launch 19.7 s (Matplotlib builds its font cache once), then 1.12 s and 1.12 s (after fix 2) |
| Frozen functional smoke test (console build), R on PATH | **PASS.** New project, CSV import, declared design, one-way ANOVA in R: F = 61.00000000000003 (reference 61.0, tolerance 1e-10), p = 6.241373738222665e-08 (reference 6.2413737382227e-08, tolerance 1e-12), df 2 and 15. Graph saved and exported as PDF, PNG, SVG and TIFF (after fix 3) |
| Same exports from the development environment | The frozen PNG and PDF are byte-identical to the development ones (SHA-256 `a153df62…` and `94dedda4…`) |
| R script inside the bundle | The same SHA-256 as in the repository (`064e3d2f…`) |
| Frozen smoke test with a Finder-like environment | First build: the analysis stopped with "Rscript was not found on PATH and PYR_STATEPLOT_RSCRIPT is not set"; nothing was recorded as a result. After fixes 4 and 5 (2026-12-12): **PASS**, with the same F, p, df and export sizes as above; Rscript `/usr/local/bin/Rscript` (standard location); lock status **"matches renv.lock"** |
| Lock files inside the bundle (after fix 5) | `Contents/Resources/environment/renv.lock` and `uv.lock`, linked from `Contents/Frameworks/environment`; `renv.lock` has the repository's SHA-256 (`c28368bf…`) |
| Launch through LaunchServices with the R check logged (after fix 4) | "R 4.5.2 with jsonlite 2.0.0 (found on PATH)". On this Mac the PATH given to apps opened with `open` already reaches `/usr/local/bin`, so this launch did not need the standard-location search; the `env -i` checks above are what exercise it. What Finder itself passes was not measured separately |
| Signature | `codesign`: ad-hoc, no team identifier |
| Gatekeeper (`spctl -a`) | **Rejected**, as expected without a Developer ID signature and notarisation |

## Problems found and fixed
1. **Qt version reported as "unknown".** `--check-environment` reads the PySide6-Essentials version from its package metadata, which PyInstaller does not bundle by default. Fixed with `copy_metadata("PySide6_Essentials")` in both specs.
2. **Every launch took about 16 s.** PyInstaller's Matplotlib run-time hook gives Matplotlib a new temporary configuration folder at each launch and deletes it at exit, so the font list was rebuilt every time. In the development environment the same import took 14.6 s with an empty cache and 0.21 s with a filled one. Fixed in `launch.py`: before the application is imported, Matplotlib's folder is set to `<data folder>/cache/matplotlib`, which survives between launches. If the configuration is invalid, the temporary folder stays.
3. **PDF and SVG export failed in the frozen build** with `No module named 'matplotlib.backends.backend_pdf'`. Matplotlib loads these writers by name when a figure is saved, so PyInstaller's analysis cannot see them. Fixed by listing `matplotlib.backends.backend_pdf` and `backend_svg` as hidden imports. The frozen smoke test found this; neither `--version` nor a window launch would have.

4. **R was not found when the app started with a short `PATH`** (Finder, Dock, Start menu). Fixed (owner approval 2026-12-12, ADR-009 amendment): R is now searched in a fixed order (`PYR_STATEPLOT_RSCRIPT`, the path saved in the new Settings dialog, `PATH`, then the standard install locations), and the status bar says where it was found.
5. **`renv.lock` and `uv.lock` were not bundled**, so runs said "no lockfile" and archives lacked the lock files. Fixed: both specs copy them into `environment/`, and `bootstrap/services.py::environment_file` looks there when frozen.

## Rebuild for M9 (2026-12-19)

The first build since M4. Same Mac and tools, still signed ad hoc and not tested on a clean machine.

- **Serious problem found and fixed: the application's recipe bundled only one of the seven R scripts** (`one_way_anova.R`). The correction noted for M5 had reached the smoke test's recipe only. A packaged application could not have run two-group tests, two-way ANOVA, Kruskal–Wallis, correlation, regression or descriptive statistics. The smoke test could not notice, because it is a separate program.
- **So that it cannot return:**
  - both recipes now take their contents from `packaging/pyinstaller/recipe.py`, which finds the data files instead of listing them;
  - `python packaging/pyinstaller/recipe.py <package>` compares a built package with the repository by checksum;
  - `--check-environment` has a new line, "Program files", so the application itself can be asked;
  - unit tests cover all three.

| Check | Result |
|---|---|
| Data files in the application and in the smoke test, against the repository | 20 of 20 identical in both |
| `--check-environment` with a short `PATH`, as from Finder | All OK: 7 R scripts, database version 9, R 4.5.2 found in a standard location, PySide6 6.12.0 |
| Launch through LaunchServices with a scratch data folder | The window starts and R is found; stopped afterwards |
| Frozen smoke test with a short `PATH`, now with every R script, Dunnett, graphs in four formats, a figure with an arrow, eight reports, and an archive opened again | **PASS**, all 59 checks |
| Numbers stored by the frozen build and by the checkout | Identical files |
| Size | 251 MB, 1,160 files |

**Rebuilt after the last change of the security review (same day).** Both packages match the repository (20 of 20 files). `--check-environment` with a short `PATH` is all OK, the frozen smoke test passes all 59 checks, and its stored numbers are identical to the checkout's. Size: 251 MB, 1,160 files. The window of this build was not opened.

**Rebuilt after M9 slice 3, keyboard use and window texts (same day).** The list of the window's texts is a new data file, and the recipe found it by itself: 21 of 21 files match in both packages. `--check-environment` with a short `PATH` is all OK, the frozen smoke test passes all 59 checks, and its stored numbers are identical to the checkout's. Size: 252 MB, 1,161 files. The window of this build was not opened.

**Rebuilt after M9 slice 4, user guide and release documents (2026-12-20).** The licence texts of most parts (Qt, PyArrow, Pillow, Matplotlib and others) were missing from the package. The recipe now collects them into `licences/` and stops if a part has none. 70 of 70 files match in both packages. `--check-environment` with a short `PATH` is all OK, the frozen smoke test passes all 59 checks, and its stored numbers are identical to the checkout's. Size: 253 MB, 1,210 files. The window of this build was not opened. Python's own licence is read from the Python installation that builds the package. Sharing the package is not cleared: see `docs/release/LICENCE_CHECKLIST.md`.

**Rebuilt with the licences of the code inside Qt (same day).** `licences/qt-for-python/THIRD_PARTY_IN_QT.txt` is new: 71 of 71 files match in both packages. The environment check and the frozen smoke test pass, with numbers identical to the checkout's. Size: 253 MB, 1,211 files. The window of this build was not opened.

**Rebuilt with the licences of OpenSSL and ncurses (same day).** Both are beside Python's licence: 73 of 73 files match in both packages. The environment check and all 59 checks of the frozen smoke test pass, with numbers identical to the checkout's. Size: 253 MB, 1,213 files. The window of this build was not opened.

**Rebuilt with Python's licence page (same day).** 74 of 74 files match in both packages. The environment check and all 59 checks of the frozen smoke test pass, with numbers identical to the checkout's. Size: 253 MB, 1,214 files. The window of this build was not opened.

**Rebuilt with the licences of HACL\*, BLAKE2 and SQLite (same day).** 75 of 75 files match in both packages. The environment check and all 59 checks of the frozen smoke test pass, with numbers identical to the checkout's. Size: 253 MB, 1,215 files. The window of this build was not opened.

**Rebuilt after M10 and M11 slices 1–3 (2026-12-22).** Built from the working tree, which held uncommitted M11 slice 3 work (time-course graphs). Same Mac, on battery, still signed ad hoc. 79 of 79 files match in both packages. `--check-environment` with a short `PATH` is all OK (7 R scripts, database version 13, R 4.5.2 found in a standard location, PySide6 6.12.0). All 59 checks of the frozen smoke test pass with a short `PATH`, and the stored numbers are identical to the checkout's. Launched through LaunchServices with a scratch data folder: the window starts and R is found; stopped afterwards and not driven. Size: 253 MB, 1,219 files. The smoke test does not yet exercise the M10/M11 features.

## Problems found and not fixed
| Problem | Effect | What it needs |
|---|---|---|
| **R is not bundled.** The user must install R 4.5 with jsonlite. | A machine without R can import, design and draw graphs from data, but cannot run analyses. | An owner decision; bundling R has licence, size and signing consequences. |
| **R discovery on Windows and Linux is untested on those systems.** | The search folders are tested with fake folders only. | The Windows run (ADR-001 condition 1). |
| **No Developer ID signature and no notarisation.** | Gatekeeper rejects the app; other users would have to override a security warning. | An Apple Developer account (owner decision), then `codesign --options runtime` with entitlements and `notarytool`. |
| **No clean machine.** | Missing system libraries, first-run prompts and Gatekeeper behaviour are untested. | A clean macOS user account or virtual machine. |
| **Bundle identifier is a placeholder** (`local.pyrstateplot.prototype`). | Must not be released as is. | Choose the release identifier (needs a domain or another reverse-DNS name). |
| **Icon is the Tauri spike's placeholder icon.** | Cosmetic. | A project icon. |
| **The app's own Matplotlib cache lives in the data folder.** | About 284 KB; it is rebuilt automatically if deleted. | Nothing for now; revisit if a cache folder setting is added. |

## What this does not show
- Nothing about Windows (condition 1 and the Windows half of condition 2).
- Not a timing benchmark: one Mac, on battery with Low Power Mode, a few runs.
- The window was started and stopped but not driven; the GUI tests run unfrozen (`tests/ui`).
- The frozen smoke test uses the synthetic reference data only (`prototype_data/reference_groups.csv`), as a packaging check, not as scientific validation.
