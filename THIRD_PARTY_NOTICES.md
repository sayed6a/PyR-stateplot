# Third-party notices

PyR stateplot is free software under the GNU General Public License, version 3 or later (file `LICENSE`). It is built with the work of many others. Their parts keep their own licences.

**A packaged copy of the program contains the full licence texts in its folder `licences`.** In the program, choose Help › Third-party Notices and click Show Licence Files.

## Qt

The window uses **Qt** and **Qt for Python**, Copyright (C) The Qt Company Ltd. and other contributors, under the **GNU Lesser General Public License, version 3**. They were not changed. You may replace them with your own version. How to do that, and where to get the source code, is in `licences/qt-for-python/NOTICE.md`.

Qt contains code by others. Each piece, with its authors and licence, is in `licences/qt-for-python/THIRD_PARTY_IN_QT.txt`. Two of them ask to be named here:

- Portions of this software are copyright © 2026 The FreeType Project (www.freetype.org). All rights reserved.
- This software is based in part on the work of the Independent JPEG Group.

## Parts of the program

| Part | Version | Licence | Used for |
|---|---|---|---|
| annotated-types | 0.8.0 | MIT | type descriptions, for Pydantic |
| contourpy | 1.4.0 | BSD-3-Clause | for Matplotlib |
| cycler | 0.12.1 | BSD-3-Clause | for Matplotlib |
| et_xmlfile | 2.0.0 | MIT; parts under the Python licence | for openpyxl |
| fonttools | 4.68.0 | MIT; the fonts for its tests have their own, see `LICENSE.external` | fonts, for Matplotlib |
| kiwisolver | 1.5.1 | BSD-3-Clause | for Matplotlib |
| matplotlib | 3.11.2 | Matplotlib licence (based on that of Python); the DejaVu and STIX fonts have their own | draws graphs, figures and reports |
| numpy | 2.5.4 | BSD-3-Clause; parts under 0BSD, MIT, Zlib and CC0-1.0 | numbers |
| openpyxl | 3.1.5 | MIT | reads Excel files |
| packaging | 26.3 | Apache-2.0 or BSD-2-Clause | for Matplotlib |
| pillow | 13.0.0 | MIT-CMU; the image libraries inside have their own | reads and writes images |
| pyarrow | 26.0.1 | Apache-2.0; the libraries inside have their own | stores the data |
| pydantic | 2.14.3 | MIT | checks settings and results |
| pydantic_core | 2.50.4 | MIT | for Pydantic |
| pyparsing | 3.3.3 | MIT | for Matplotlib |
| PySide6_Essentials | 6.12.0 | LGPL-3.0 (also offered under GPL-2.0 or GPL-3.0) | the window: Qt 6.12.0 and Qt for Python |
| python-dateutil | 4.0.0 | Apache-2.0; older parts BSD-3-Clause | for Matplotlib |
| shiboken6 | 6.12.0 | LGPL-3.0 (also offered under GPL-2.0 or GPL-3.0) | for Qt for Python |
| typing_extensions | 4.16.0 | PSF-2.0 | for Pydantic |
| typing-inspection | 0.4.5 | MIT | for Pydantic |
| tzdata | 2026.6 | Apache-2.0 | time zones, where the system has none |
| Python | 3.13.15 | PSF-2.0; the libraries inside have their own | runs the program |
| OpenSSL | 3.0.21 | Apache-2.0 | comes with Python: checksums and secure connections |
| ncurses | 6.5 | X11 licence, in the version of the ncurses authors | comes with Python on macOS: text in a terminal |
| Expat, libmpdec, mimalloc and other code inside Python | with Python 3.13.15 | their own, in `Python-INCLUDED-SOFTWARE.txt` | parts of Python |
| HACL\*, BLAKE2 and SQLite, inside Python | with Python 3.13.15; SQLite 3.50.4 | MIT; BLAKE2 and SQLite in the public domain (`HACL-BLAKE2-SQLite.txt`) | checksums; the sqlite3 module |
| PyInstaller start-up program | 6.22.3 | GPL-2.0-or-later, with an exception for built programs | starts the packaged program |

## Fonts

Exported PDF files contain the characters they use from the DejaVu Sans font, which comes with Matplotlib. Its licence, `LICENSE_DEJAVU`, allows copying and distributing the font with its notice.

## Used, but not included

Statistical tests run in your own installation of R, as a separate program.

| Part | Tested version | Licence |
|---|---|---|
| R | 4.5.2 | GPL-2 or GPL-3 |
| jsonlite | 2.0.0 | MIT |
| mvtnorm | 1.5-0 | GPL-2 |

## About this list

The licences were compared with the licence files of the installed packages on 2026-12-20. This is not legal advice. Open points are in `docs/release/LICENCE_CHECKLIST.md` in the source code.
