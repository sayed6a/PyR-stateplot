# Development setup

Reference environment (P0, 2026-11-15): macOS 26.6.2 on Apple Silicon, Python 3.13.15 (python.org build), **uv 0.12.16**, R 4.5.2 with jsonlite 2.0.0.

```sh
uv sync                                    # create .venv from uv.lock (about 1.8 GiB)
uv run pyr-stateplot --check-environment   # Python, R and Qt status
uv run pyr-stateplot                       # launch the Qt window
uv run ruff check . && uv run ruff format --check .
uv run pytest --cov                        # Qt tests need a display or QT_QPA_PLATFORM=offscreen
uv lock --check                            # confirm uv.lock matches pyproject.toml
uv run python -m tests.fixtures.data_files out/   # write the import test files for inspection
uv run python scripts/benchmark_p2_import.py      # P2 import and grid benchmark
```

Rules: never hand-edit `uv.lock`; change dependencies only through `pyproject.toml` plus `uv lock`, with an ADR for any deviation from PRD v1.1 §5 (CLAUDE.md §6). Set `PYR_STATEPLOT_RSCRIPT` to an absolute `Rscript` path if R is not on `PATH`, and `PYR_STATEPLOT_DATA_DIR` to an absolute folder to keep logs out of the default per-user location.
