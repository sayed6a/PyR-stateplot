# Environment audit

- **Audit date:** 2026-11-13
- **Method:** version and help commands only. Nothing was installed, upgraded or reconfigured.

## 1. Machine

| Item | Value | PRD v1.1 §4.1 reference | Match |
|---|---|---|---|
| OS | macOS 26.6.2 (build 25G83), Darwin 25.6.0 | macOS on Apple Silicon | Yes |
| CPU | Apple M4, 10 cores, arm64 | Apple M4 | Yes |
| RAM | 17,179,869,184 bytes (16 GiB) | 16 GB | Yes |
| Disk | 228 GiB volume, **16 GiB free (93% used)** | 256 GB | Yes, but free space is a risk (see §5) |
| Windows host | None available | Windows 11 x86-64 | **Not available** |

## 2. Tools

| Tool | Installed | Version found | PRD v1.1 wants | Status |
|---|---|---|---|---|
| Git | Yes | 2.50.1 (Apple Git-155) | current | OK |
| uv | Yes | 0.12.16 (Homebrew) | pin the installed release | OK, pin 0.12.16 in docs/CI |
| Python 3.14 | Yes | **3.14.7** (Homebrew, arm64) | 3.14.10 | Patch version differs |
| Python 3.13 | Yes | **3.13.15** (python.org framework, arm64); this is the default `python3` | 3.13.18 | Patch version differs |
| Python 3.12 / 3.9 | Yes | 3.12.14 (Homebrew), 3.9.6 (system) | not used | Ignore |
| conda | Yes | 25.7.0 | not used | Must not leak into the uv environment |
| R / Rscript | Yes | **4.5.2** (2025-10-31), arm64, `/usr/local/bin/Rscript` | 4.6.2 | **Minor version differs** |
| R `jsonlite` | Yes | 2.0.0 | 2.0.0 | OK |
| R `renv` | **No** | — | 1.3.1 | Missing |
| R `arrow` | No | — | not required in prototype | Relevant to the CSV-vs-Parquet transfer decision |
| SQLite (CLI) | Yes | 3.51.0 | stdlib | OK |
| SQLite (Python 3.13 stdlib) | Yes | 3.50.4 | stdlib | OK |
| C toolchain | Yes | Apple clang 17.0.0, Command Line Tools 26.0 | only if needed | OK |
| Full Xcode | No | `xcodebuild` unavailable (CLT only) | not required for P0–P6 | May matter for signing/packaging later |
| Node / npm | Yes | 26.9.0 / 11.19.1 | needed for P7 | OK |
| Rust (`rustc`, `cargo`) | **No** | — | needed for P7 (Tauri 2) | Missing; install only when P7 is authorised |
| pnpm | No | — | optional | npm is enough |
| GitHub CLI | Yes | 2.101.0 | for CI/remote | OK; no remote exists yet |
| Homebrew | Yes | 7.0.7 | — | OK |
| pandoc, quarto, LaTeX, Ghostscript | No | — | not in prototype scope | Not needed |

Python packages in the default `python3` (3.13.15): PySide6, numpy, scipy, pandas, polars, pyarrow, matplotlib, pydantic, openpyxl, pytest and ruff are **all absent**. That is expected and fine: PRD v1.1 §6.2 requires them in a uv-managed project environment, not the global interpreter.

Other installed R packages noted (not required by the prototype): car 3.1-5, lme4 2.0-6, lmerTest 3.2-1, nlme 3.1-168, effectsize 1.0.3, ggplot2 4.0.1, broom 1.0.12, performance 0.17.1, survival 3.8-6. Missing: emmeans, multcomp, rstatix, afex, testthat, DHARMa, pwr.

## 3. Check of the PRD's numerical reference values

The fixture in PRD v1.1 §12.2 was run through base R (`stats::aov`, `stats::TukeyHSD`) on the installed R 4.5.2. This is a check that the specification's expected values are right, not an implementation of P4.

| Quantity | PRD v1.1 §12.3–12.5 | R 4.5.2 output | Agreement |
|---|---|---|---|
| df | 2, 15 | 2, 15 | Exact |
| F | 61.0 | 61.0000000000 | Exact |
| p | ≈ 6.2413737382227e-08 | 6.2413737382227e-08 | All printed digits |
| Within-group mean square | 2.0 | 2.000000 | Exact |
| Group SDs | 1.414214 each | 1.414214 each | Exact to 6 d.p. |
| Tukey A − Control | diff 5, p ≈ 0.0000547217 | 5, 5.472174281e-05 | Yes |
| Tukey B − Control | diff 9, p ≈ 0.0000000393 | 9, 3.926658232e-08 | Yes |
| Tukey B − A | diff 4, p ≈ 0.0005321828 | 4, 5.321828248e-04 | Yes |

Tukey 95% intervals from the same run, which the PRD does not list and which P4 tests can use: ±2.120825561 around each difference (e.g. A − Control: 2.879174439 to 7.120825561).

The reference values in the PRD are correct, and R 4.5.2 reproduces them. R names the contrasts `Treatment_A-Control`, `Treatment_B-Control`, `Treatment_B-Treatment_A`.

## 4. Dependency baseline: what is and is not confirmed

Nothing in PRD v1.1 §5 has been resolved or installed. The audit prompt forbids installs, so every line below is **unverified** and must be settled by a real `uv lock` and `uv sync` in P0.

| Item | Pinned in PRD | What P0 must confirm |
|---|---|---|
| PySide6 | 6.12.0 | Exists on PyPI; arm64 macOS wheel for the chosen CPython; Windows x86-64 wheel; licence (LGPLv3/GPLv3/commercial) |
| NumPy | 2.5.4 | Exists; cp313 and cp314 wheels on both platforms |
| SciPy | 1.18.1 | Exists; compatible with the NumPy pin |
| pandas | 3.1.1 | Exists; compatible with NumPy and PyArrow pins |
| Polars | 2.1.0 | Exists; "adapter only", so P0 should question whether it belongs in the base install before a milestone uses it (CLAUDE.md §6) |
| PyArrow | 26.0.1 | Exists; cp314 wheels on both platforms (historically the slowest package to support a new CPython) |
| Matplotlib | 3.11.2 | Exists; QtAgg works with PySide6 6.12 |
| Pydantic | 2.14.3 | Exists; `pydantic-core` wheel for the chosen CPython |
| openpyxl | 3.1.5 | Exists |
| pytest / pytest-cov / Ruff | 9.2.0 / 7.1.0 / 0.16.8 | Exist |
| hatchling | ≥1.26,<2 | Resolves |
| Python | 3.14.10 | `uv python install 3.14.10` succeeds, or the installed 3.14.7 is accepted by ADR |
| R | 4.6.2 | Not installed; 4.5.2 is. Needs a decision (OD-3) |
| renv | 1.3.1 | Not installed; installing it is an explicit setup step |

If any pin fails to resolve, P0 must record the failure, test an alternative and write an ADR. It must not drift silently.

## 5. Risks from the environment

1. **Disk space: 16 GiB free.** A uv environment with PySide6, PyArrow, SciPy, pandas, Polars and Matplotlib is on the order of 1.5–2 GiB. A uv-managed Python 3.14.10 adds roughly 100 MB. That fits. The pressure comes later: the 1,000,000-row benchmark fixtures (P2/P8), the Rust toolchain plus a Tauri build tree (P7, typically several GiB), and packaging experiments. Space should be freed before P7 at the latest.
2. **R is 4.5.2, not 4.6.2.** Base `aov`/`TukeyHSD` give the reference values on 4.5.2, so P0–P4 are not blocked technically. The gap is a reproducibility-record and specification question, not a numerical one.
3. **Python patch versions differ** (3.14.7 vs 3.14.10; 3.13.15 vs 3.13.18). uv can fetch an exact managed build, which needs network access and owner approval because it is an install.
4. **Several Pythons and conda are on `PATH`.** The default `python3` is 3.13.15. All project commands must go through `uv run` so the interpreter is never ambiguous.
5. **No Windows machine and no CI remote.** The PRD v1.1 P0 exit gate says the app launches on both target OSes. That cannot be demonstrated from this machine. Windows results will be `NOT RUN` until a GitHub remote with Windows runners exists.
6. **No Rust toolchain.** Only relevant at P7.
7. **Command Line Tools only, no full Xcode.** Sufficient for P0–P6. Code signing and notarisation of a distributable app will need more, but that is outside the prototype.

## 6. Commands run

All read-only. Exit status in the right-hand column.

| Command | Exit |
|---|---|
| `sw_vers`, `uname -a`, `uname -m` | 0 |
| `sysctl -n machdep.cpu.brand_string hw.memsize hw.ncpu` | 0 |
| `df -h .` | 0 |
| `git status` | 128 (not a repository) |
| `git --version` | 0 |
| `which -a python3 python python3.11 python3.12 python3.13 python3.14` | 1 (some names absent) |
| `python3 --version`, `/opt/homebrew/bin/python3 --version`, `/usr/bin/python3 --version`, `/opt/homebrew/bin/python3.12 --version` | 0 |
| `uv --version`, `uv python list --only-installed` | 0 |
| `python3 -c …importlib.metadata…` (package presence) | 0 |
| `python3 -c 'import sqlite3; print(sqlite3.sqlite_version)'`, `sqlite3 --version` | 0 |
| `which Rscript R`, `Rscript --version`, `file /usr/local/bin/Rscript` | 0 |
| `Rscript -e …installed.packages…`, `Rscript -e …R.version/.libPaths…` | 0 |
| `Rscript -e …aov/TukeyHSD on the §12.2 fixture…` | 0 |
| `clang --version`, `xcode-select -p`, `pkgutil --pkg-info=com.apple.pkg.CLTools_Executables` | 0 |
| `node -v`, `npm -v`, `gh --version`, `brew --version`, `conda --version`, `java -version` | 0 |
| `xcodebuild -version` | 1 (CLT only) |
| `rustc`, `cargo`, `pnpm`, `pipx`, `pyenv`, `pandoc`, `quarto`, `gs`, `tectonic`, `pdflatex` (`--version`) | 127 (not installed) |
| `cmp` of the two PRD pairs | 0 (identical) |
| `mkdir -p`, `cp -n` of the pack to the repository root | 0 |
