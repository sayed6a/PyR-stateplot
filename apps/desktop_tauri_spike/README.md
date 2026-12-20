# Tauri comparison spike (P7)

A thin Tauri 2 + React + TypeScript window over the same Python core as the Qt shell. It exists so that P8 can compare the two shells on evidence (ADR-001). It is **not** a product and has **not** been chosen. See ADR-014 for the design and `docs/testing/P7_SHELL_COMPARISON.md` for the results.

What it does: open a project, list its datasets and preview their rows (up to millions, loaded in blocks of 256), run the reference one-way ANOVA (classical or Welch) through the same R engine, read stored analyses, and preview the same Matplotlib graphs. All scientific work happens in Python. Rust only starts the backend, passes typed requests along and enforces limits. TypeScript only draws the window.

What it does not do: import, experimental design, figure layout, export, archives. Those are only in the Qt shell.

## Layout

| Part | Where | Role |
|---|---|---|
| Python backend | `src/pyr_stateplot/interfaces/jsonl/` | JSON Lines protocol v1.0 over stdin/stdout. 12 allowed operations, size limits, three worker lanes, cancellation. |
| Rust host | `src-tauri/src/` | Starts and watches the backend, one typed command per operation, checks IDs and limits, passes graph pictures through a private temporary folder. |
| Window | `src/` | React components; `bench.ts` is only included in benchmark builds. |
| Permissions | `src-tauri/capabilities/main.json`, `tauri.conf.json` | The window may call the listed commands and listen to two events. Nothing else: no file system, shell, network, its own dialogs or `eval`. |

## Requirements

**The tools below were deleted on 2026-12-11 at the owner's request.** Rebuilding the spike means downloading them again, with approval. The lockfiles here pin the same versions.

Everything stays inside the project folder (all Git-ignored):

- Rust 1.100.1 in `.toolchain/rust`, crates in `.toolchain/cargo` (`CARGO_HOME`).
- Node 26 / npm 11. Packages are installed in `node_modules` from `package-lock.json`, with install scripts blocked.
- The project's Python environment (`uv sync` at the top of the repository) and R as for the Qt shell.

Set up the shell once per terminal, from this folder:

```sh
export PATH="$PWD/../../.toolchain/rust/bin:$PATH" CARGO_HOME="$PWD/../../.toolchain/cargo"
npm ci --ignore-scripts --cache ../../.toolchain/npm-cache   # first time only
```

## Build and run

```sh
npx --no-install tauri build --ci --bundles app -- --locked
open "src-tauri/target/release/bundle/macos/PyR stateplot Tauri spike.app"
# or start it with a project already open:
"src-tauri/target/release/bundle/macos/PyR stateplot Tauri spike.app/Contents/MacOS/pyr-stateplot-tauri-spike" --project /absolute/path/to/project
```

The first build takes about 75 s. Later builds take about 45 s. The app is 8.4 MiB because it does **not** contain Python (see "Packaging" below).

## Tests

```sh
npm test                                              # 7 tests of the grid's block loading
npx --no-install tsc --noEmit                         # type check
(cd src-tauri && cargo test --locked --release)       # 19 Rust tests, incl. the real backend
```

From the repository root, the Python side is covered by `tests/unit/test_jsonl_protocol.py` and `tests/integration/test_jsonl_backend.py` (part of the normal `pytest` run).

`rustfmt` and `clippy` are not part of the downloaded minimal Rust toolchain, so Rust formatting and lint checks have not been run.

## Benchmark build

Measurement commands exist only in a separate build. The ordinary build above has none:

```sh
npx --no-install tauri build --ci --bundles app --features benchmark \
  --config src-tauri/tauri.benchmark.conf.json -- --locked
cd ../.. && uv run python scripts/benchmark_p7_shells.py --output docs/testing/benchmarks
```

Leave both windows uncovered while it runs (about 4 minutes): macOS stops drawing covered WebKit windows, and the script repeats a run when that happens. Rebuild the ordinary app afterwards. Both builds write to the same folder.

## Packaging (not done in P7)

The spike starts the checkout's `.venv/bin/python` (`development_python()` in `src-tauri/src/main.rs`). A distributable app would also have to:

1. Bundle a Python runtime and the core as a Tauri "sidecar" (for example a PyInstaller or python-build-standalone build), about the size of the Qt shell's Python part without PySide6.
2. Find `Rscript` when launched from Finder. Finder starts apps with a minimal `PATH`, so `PYR_STATEPLOT_RSCRIPT` or a settings entry would be needed (the same problem applies to a packaged Qt shell).
3. Sign and notarise the app, the sidecar and every native library inside it.

None of these steps has been tried, so neither shell's packaging effort is measured. Windows and Linux have not been tested.
