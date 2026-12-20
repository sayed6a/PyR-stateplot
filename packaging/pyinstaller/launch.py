"""Entry point of the packaged application (M0 packaging prototype).

The same as ``pyr-stateplot``: without options it opens the window, and
``--version`` and ``--check-environment`` work as on the command line.
"""

import os

from pyr_stateplot.bootstrap.app_config import load_config
from pyr_stateplot.shared.errors import ConfigurationError


def _keep_matplotlib_cache() -> None:
    """Give Matplotlib a cache folder that survives between launches.

    PyInstaller's Matplotlib run-time hook points MPLCONFIGDIR at a new temporary folder
    and deletes it at exit, so every launch rebuilt the font list (about 15 s on the
    prototype Mac). This entry script runs after the run-time hooks, so it can replace
    that folder with one inside the application's data folder. If the configuration is
    invalid, the temporary folder stays and the application reports the error itself.
    """
    try:
        cache = load_config().data_dir / "cache" / "matplotlib"
        cache.mkdir(parents=True, exist_ok=True)
    except (ConfigurationError, OSError):
        return
    os.environ["MPLCONFIGDIR"] = str(cache)


_keep_matplotlib_cache()

from pyr_stateplot.__main__ import main  # noqa: E402  (after MPLCONFIGDIR is set)

raise SystemExit(main())
