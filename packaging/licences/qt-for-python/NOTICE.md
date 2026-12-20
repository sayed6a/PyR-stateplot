# Qt and Qt for Python

This program uses Qt 6.12.0 and Qt for Python (PySide6-Essentials and shiboken6) 6.12.0,
Copyright (C) The Qt Company Ltd. and other contributors. They are used under the GNU Lesser
General Public License, version 3: see `LGPL-3.0.txt` in this folder, and the GNU General
Public License, version 3, which it refers to, in the file `LICENSE` of this program.

They were not changed. They are separate libraries that the program loads when it starts.

## Source code

- Qt 6.12.0: https://download.qt.io/official_releases/qt/6.12/6.12.0/
- Qt for Python 6.12.0: https://download.qt.io/official_releases/QtForPython/pyside6/

## Using your own version of these libraries

You may change these libraries and run the program with your version. You may also
reverse-engineer the program to debug such changes.

On macOS:

1. Build Qt or Qt for Python 6.12 for your computer.
2. In a copy of the program, choose Show Package Contents. The libraries are in
   `Contents/Frameworks/PySide6`, those of Qt in `Contents/Frameworks/PySide6/Qt/lib`.
   Replace the ones you changed.
3. Sign the copy again, because macOS does not start a program whose files have changed:
   `codesign --force --deep --sign - "PyR stateplot.app"`

On Windows, the libraries are in the folder `_internal\PySide6` beside the program. Replace
the files there.

Qt contains code by others, with licences of their own: see `THIRD_PARTY_IN_QT.txt` in this
folder. It was collected from the source code of Qt 6.12.0.
