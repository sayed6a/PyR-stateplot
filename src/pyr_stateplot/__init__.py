"""PyR stateplot: GUI-first scientific analysis and publication-figure application.

Layer packages and their import rules (see docs/architecture/ADR-002-runtime-boundaries.md):

- ``domain``: scientific and project concepts; standard library only.
- ``application``: use-case coordination; depends on ``domain`` and abstractions.
- ``infrastructure``: concrete adapters (SQLite, files, R process, rendering).
- ``presentation``: user-interface shells (Qt now; Tauri spike later).
- ``shared`` and ``bootstrap``: cross-cutting utilities with no UI or R imports.
"""

__all__ = ["APP_DISPLAY_NAME", "APP_ID", "COPYRIGHT", "LICENSE_NOTICE", "__version__"]

__version__ = "0.1.0"
APP_DISPLAY_NAME = "PyR stateplot"
APP_ID = "pyr-stateplot"
# The project's licence is GPL-3.0-or-later (LICENSE, ADR-015).
COPYRIGHT = "Copyright (C) 2026 Sayed Abdullah and PyR stateplot contributors"
LICENSE_NOTICE = (
    "Free software under the GNU General Public License, version 3 or any later version.\n"
    "It comes with ABSOLUTELY NO WARRANTY.\n"
    "The licence is in the LICENSE file and at https://www.gnu.org/licenses/gpl-3.0.html"
)
