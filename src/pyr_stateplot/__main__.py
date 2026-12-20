"""Command-line entry point (`pyr-stateplot` or `python -m pyr_stateplot`).

The GUI is imported only when it is launched, so `--version` and
`--check-environment` work even when PySide6 is not installed.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence

from pyr_stateplot import APP_DISPLAY_NAME, COPYRIGHT, LICENSE_NOTICE, __version__

EXIT_OK = 0
EXIT_CHECK_FAILED = 1
EXIT_GUI_UNAVAILABLE = 2


def _parse_args(argv: Sequence[str] | None) -> argparse.Namespace:
    # The raw formatter keeps the line breaks of the version text.
    parser = argparse.ArgumentParser(
        prog="pyr-stateplot",
        description=APP_DISPLAY_NAME,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"{APP_DISPLAY_NAME} {__version__}\n{COPYRIGHT}\n{LICENSE_NOTICE}",
    )
    parser.add_argument(
        "--check-environment",
        action="store_true",
        help="report Python, R and Qt availability and exit (status 1 if any check fails)",
    )
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = _parse_args(argv)

    if args.check_environment:
        from pyr_stateplot.bootstrap.app_config import load_config
        from pyr_stateplot.bootstrap.dependency_check import (
            format_report,
            has_errors,
            run_environment_checks,
        )

        results = run_environment_checks(load_config())
        print(format_report(results))
        return EXIT_CHECK_FAILED if has_errors(results) else EXIT_OK

    try:
        from pyr_stateplot.presentation.qt.main import main as gui_main
    except ImportError as exc:
        print(
            f"{APP_DISPLAY_NAME} cannot start its window: {exc}. "
            "Install the project dependencies (PySide6) and try again.",
            file=sys.stderr,
        )
        return EXIT_GUI_UNAVAILABLE
    return gui_main(sys.argv[:1] if argv is None else [sys.argv[0], *argv])


if __name__ == "__main__":
    raise SystemExit(main())
