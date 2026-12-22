import os
import unittest
from pathlib import Path

from pyr_stateplot.bootstrap.app_config import (
    DATA_DIR_ENV_VAR,
    RSCRIPT_ENV_VAR,
    load_config,
)
from pyr_stateplot.shared.errors import ConfigurationError

HOME = Path("/home/tester")
ROOT = Path(os.path.abspath(os.sep))  # with the drive letter on Windows


class AppConfigTests(unittest.TestCase):
    def test_macos_default_data_dir(self):
        cfg = load_config(env={}, platform="darwin", home=HOME)
        self.assertEqual(cfg.data_dir, HOME / "Library" / "Application Support" / "PyR stateplot")
        self.assertEqual(cfg.log_dir, cfg.data_dir / "logs")
        self.assertIsNone(cfg.rscript_override)

    def test_windows_uses_appdata(self):
        env = {"APPDATA": "C:/Users/t/AppData/Roaming"}
        cfg = load_config(env=env, platform="win32", home=HOME)
        self.assertEqual(cfg.data_dir, Path("C:/Users/t/AppData/Roaming") / "PyR stateplot")

    def test_linux_uses_xdg_data_home(self):
        cfg = load_config(env={"XDG_DATA_HOME": "/xdg"}, platform="linux", home=HOME)
        self.assertEqual(cfg.data_dir, Path("/xdg/pyr-stateplot"))

    def test_linux_fallback_without_xdg(self):
        cfg = load_config(env={}, platform="linux", home=HOME)
        self.assertEqual(cfg.data_dir, HOME / ".local" / "share" / "pyr-stateplot")

    def test_absolute_overrides_are_used(self):
        data, rscript = ROOT / "data" / "pyr", ROOT / "opt" / "R" / "bin" / "Rscript"
        cfg = load_config(
            env={DATA_DIR_ENV_VAR: str(data), RSCRIPT_ENV_VAR: str(rscript)},
            platform="darwin",
            home=HOME,
        )
        self.assertEqual(cfg.data_dir, data)
        self.assertEqual(cfg.rscript_override, rscript)

    def test_relative_overrides_are_rejected(self):
        with self.assertRaises(ConfigurationError) as ctx:
            load_config(env={DATA_DIR_ENV_VAR: "relative/dir"}, platform="darwin", home=HOME)
        self.assertEqual(ctx.exception.details["value"], "relative/dir")
        with self.assertRaises(ConfigurationError):
            load_config(env={RSCRIPT_ENV_VAR: "Rscript"}, platform="darwin", home=HOME)

    def test_blank_overrides_are_ignored(self):
        env = {DATA_DIR_ENV_VAR: "  ", RSCRIPT_ENV_VAR: ""}
        cfg = load_config(env=env, platform="darwin", home=HOME)
        self.assertIsNone(cfg.rscript_override)
        self.assertEqual(cfg.data_dir.parent.name, "Application Support")

    def test_config_is_immutable(self):
        cfg = load_config(env={}, platform="darwin", home=HOME)
        with self.assertRaises(AttributeError):
            cfg.version = "9.9.9"  # type: ignore[misc]
