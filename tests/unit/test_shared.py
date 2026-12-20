import logging
import tempfile
import tomllib
import unittest
import uuid
from pathlib import Path

import pyr_stateplot
from pyr_stateplot.shared.errors import ConfigurationError, EnvironmentCheckError, PyrStateplotError
from pyr_stateplot.shared.ids import is_valid_id, new_id
from pyr_stateplot.shared.logging_config import LOG_FILE_NAME, configure_logging

REPO_ROOT = Path(__file__).resolve().parents[2]


class VersionTests(unittest.TestCase):
    def test_package_version_matches_pyproject(self):
        project = tomllib.loads((REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8"))
        self.assertEqual(project["project"]["version"], pyr_stateplot.__version__)


class IdTests(unittest.TestCase):
    def test_new_id_is_canonical_uuid4(self):
        value = new_id()
        self.assertTrue(is_valid_id(value))
        self.assertEqual(uuid.UUID(value).version, 4)
        self.assertEqual(len(value), 36)

    def test_new_ids_are_unique(self):
        self.assertEqual(len({new_id() for _ in range(2000)}), 2000)

    def test_is_valid_id_rejects_other_forms(self):
        upper = new_id().upper()
        self.assertFalse(is_valid_id(upper))
        self.assertFalse(is_valid_id(str(uuid.uuid1())))
        self.assertFalse(is_valid_id("not-a-uuid"))
        self.assertFalse(is_valid_id(None))
        self.assertFalse(is_valid_id(uuid.uuid4()))


class ErrorTests(unittest.TestCase):
    def test_to_dict_contains_code_message_and_details(self):
        err = ConfigurationError("bad value", details={"field": "data_dir"})
        expected = {
            "code": "configuration_error",
            "message": "bad value",
            "details": {"field": "data_dir"},
        }
        self.assertEqual(err.to_dict(), expected)

    def test_code_override_does_not_change_class_default(self):
        err = PyrStateplotError("x", code="custom_code")
        self.assertEqual(err.code, "custom_code")
        self.assertEqual(PyrStateplotError.code, "pyr_stateplot_error")

    def test_subclasses_are_catchable_as_base(self):
        with self.assertRaises(PyrStateplotError):
            raise EnvironmentCheckError("missing runtime")

    def test_details_are_copied(self):
        source = {"a": 1}
        err = PyrStateplotError("x", details=source)
        source["a"] = 2
        self.assertEqual(err.details, {"a": 1})


class LoggingTests(unittest.TestCase):
    def tearDown(self):
        configure_logging(None, logging.WARNING)

    def test_configure_is_idempotent_and_writes_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            log_dir = Path(tmp) / "logs"
            logger = configure_logging(log_dir)
            first = len(logger.handlers)
            logger = configure_logging(log_dir)
            self.assertEqual(len(logger.handlers), first)
            logger.info("hello from test")
            for handler in logger.handlers:
                handler.flush()
            self.assertIn("hello from test", (log_dir / LOG_FILE_NAME).read_text(encoding="utf-8"))
            configure_logging(None)  # release the file handle before cleanup
