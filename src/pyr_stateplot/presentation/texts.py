"""The texts of the window, kept apart from the code (PRD v1.0 section 17.5, ADR-028).

Every text that the window shows goes through :func:`tr` or :func:`trn`. The English text is
its own key. ``locale/pyr-stateplot.pot`` lists them all; ``scripts/update_window_texts.py``
writes it. A translation is ``locale/<language>/LC_MESSAGES/pyr-stateplot.mo`` in the usual
gettext format, so it needs no change in the code. None is included yet.

Messages and names that come from the domain and the services stay in English: results, reports
and archives store them.
"""

from __future__ import annotations

import gettext
from collections.abc import Sequence
from pathlib import Path

DOMAIN = "pyr-stateplot"
LOCALE_DIR = Path(__file__).parent / "locale"


def load(
    folder: Path = LOCALE_DIR, languages: Sequence[str] | None = None
) -> gettext.NullTranslations:
    """The texts in the language of the environment, or in English without a translation."""
    return gettext.translation(DOMAIN, folder, languages, fallback=True)


_texts = load()


def _filled(found: str, english: str, values: dict[str, object]) -> str:
    if not values:
        return found
    try:
        return found.format(**values)
    except (LookupError, ValueError, AttributeError):  # a mistake in the translation
        return english.format(**values)


def tr(text: str, /, **values: object) -> str:
    """``text`` in the language of the window, with ``{name}`` replaced by its value."""
    return _filled(_texts.gettext(text), text, values)


def trn(one: str, many: str, count: int, /, **values: object) -> str:
    """The form that the language uses for ``count``; ``{count}`` is the number itself."""
    values["count"] = count
    return _filled(_texts.ngettext(one, many, count), one if count == 1 else many, values)
