# PyR stateplot

A desktop program for researchers: from a data file to a checked analysis, a publication figure and a report, without writing code. It is not limited to one field of science.

**Status: in development, not released.** There is no download yet. The program runs on macOS (Apple silicon); Windows has not been tested. The statistical methods have not had an independent scientific review.

## What it does

- **Keeps your original data.** Every change makes a new version, and each result shows which version it used.
- **Asks about your experiment first.** It counts independent units, not rows, and refuses a test that does not fit the design.
- **Runs the statistics in R:** descriptive statistics, t-tests, rank tests, one-way and two-way ANOVA with suitable comparisons, correlation and linear regression.
- **Links everything.** The numbers on a graph, in a figure and in a report come from the stored result. When a result is replaced, you are told.
- **Exports** graphs and figures as PDF, SVG, PNG or TIFF, reports as PDF, and whole projects as one checked archive.

It does not choose a method from your results, hide missing values, or call a result significant for you.

## Learn to use it

Read the [user guide](src/pyr_stateplot/presentation/help/user-guide.md). It is also in the program under **Help › User Guide**. What changed is in the [changelog](CHANGELOG.md), and the state of the next release in the [draft release notes](docs/release/RELEASE_NOTES.md).

## Run it from the source code

You need [uv](https://docs.astral.sh/uv/) and [R](https://cran.r-project.org) 4.5 or later, with the R packages `jsonlite` and `mvtnorm`. In the folder of the project:

```sh
uv sync                                    # installs Python and the libraries into .venv
uv run pyr-stateplot --check-environment   # says whether R and the window system are found
uv run pyr-stateplot                       # opens the program
```

To try it, import [`prototype_data/reference_groups.csv`](prototype_data/reference_groups.csv). These are invented numbers for testing.

## How far you can trust the results

Each method was compared with an independent implementation, and with published examples or certified values where these were available. The [validation report](docs/research/real_data_validation/REPORT.md) lists every comparison, its tolerance and the gaps. None of the methods is marked as scientifically verified yet.

## Citing

See [`CITATION.cff`](CITATION.cff). Please name the version of PyR stateplot and of R. There is no DOI.

## Taking part

Start with [Working on PyR stateplot](docs/development/WORKING_ON_THE_PROJECT.md) and the [development setup](docs/development/README.md).

## Licence

PyR stateplot
Copyright (C) 2026 Sayed Abdullah and PyR stateplot contributors

This program is free software: you can redistribute it and/or modify it under the terms of the GNU General Public License as published by the Free Software Foundation, either version 3 of the License, or (at your option) any later version.

This program is distributed in the hope that it will be useful, but WITHOUT ANY WARRANTY; without even the implied warranty of MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE. See the GNU General Public License for more details.

You should have received a copy of the GNU General Public License along with this program (the [`LICENSE`](LICENSE) file). If not, see <https://www.gnu.org/licenses/>.

Third-party components keep their own licences; see [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md) and the [licence decision](docs/architecture/ADR-015-open-source-licence.md).
