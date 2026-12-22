# Licence checklist for each release

For whoever prepares a release. Go through it for every build that leaves this computer. It follows ADR-001 (condition 3) and ADR-015. It was prepared by the development assistant and is not legal advice.

**Result on 2026-12-22, macOS build: not ready to share. Nothing is open; two points are prepared and are done at the release (marked Prepared). Windows not checked.**

## Qt and Qt for Python (LGPL version 3)

The duties are those named by The Qt Company on [Obligations of the GPL and LGPL](https://www.qt.io/licensing/open-source-lgpl-obligations), read on 2026-12-20.

| Duty | How it is met | State |
|---|---|---|
| Qt is linked dynamically | Separate libraries in `Contents/Frameworks/PySide6`; `otool -L` shows that the modules load them | **Met** (macOS) |
| Users can replace Qt and run the program | Tried on a copy: a changed `QtCore` was loaded by the running window after the copy was signed again with `codesign --sign -`. Without that, macOS stops the program. The steps are in `licences/qt-for-python/NOTICE.md` | **Met** for this build; **try again** on the signed and notarised one |
| A prominent notice | Help › About and Help › Third-party Notices | **Met** |
| The licence text | `licences/qt-for-python/LGPL-3.0.txt`, word for word the text at gnu.org (compared on 2026-12-20), and `LICENSE` (GPL version 3) | **Met** |
| The source code of Qt, also when it is unchanged | Our own copy of the source archives is in `third_party_sources/` (not in git; list below). The notice also names the download addresses of The Qt Company | **Prepared:** put the four archives next to the download |
| Notices of the code inside Qt | `licences/qt-for-python/THIRD_PARTY_IN_QT.txt` has the authors and licences of 55 pieces. `scripts/collect_qt_licences.py` collects them from Qt's own records in the source and stops if a licence text is missing. FreeType and the Independent JPEG Group are named in the notices, as they ask | **Met** for macOS and Windows parts, as far as Qt's records go. Parts used only on Linux (Wayland, D-Bus descriptions) are not collected. Qt has no such record for IAccessible2; check this before a Windows release |
| No extra restrictions | The program is GPL-3.0-or-later. App stores may have rules that conflict with the LGPL | **Met** for a direct download; check before using a store |

### Source archives kept

Downloaded from download.qt.io on 2026-12-20 with the owner's approval. Each file matches the SHA-256 value published there.

| File | SHA-256 |
|---|---|
| `qtbase-everywhere-src-6.12.0.tar.xz` | `a951bd163c7b80fc6b8c88d7668fb56abf91c152373e13c10666763238131307` |
| `qtsvg-everywhere-src-6.12.0.tar.xz` | `e4ab39534ec97987b1b9b60ef7f4d3253d5912a69f8c713a01753174a4029331` |
| `qtimageformats-everywhere-src-6.12.0.tar.xz` | `0943132b5db8de6b6a7f1d162682173e8763c7ed94e80fd39113292845f67762` |
| `pyside-setup-everywhere-src-6.12.0.tar.xz` | `099c1a597cf33c1b000e11cf68a0b82d216fb802bf81726efc720394f10c7751` |

When the version of Qt changes, download the new archives, unpack them and run the script again.

## The program itself (GPL version 3 or later)

| Duty | How it is met | State |
|---|---|---|
| Licence text and copyright notice | `LICENSE` in the package; Help › About; `--version` | **Met** |
| The complete source code of exactly this build | The source is public at https://github.com/sayed6a/PyR-stateplot since 2026-12-21, under GPL-3.0-or-later. A build from a commit without a tag cannot be traced to its source | **Prepared:** at the release, tag the commit the build was made from (for example `v0.1.0`) and attach the source archive of that tag next to the download |

## Other parts

| Check | Result | State |
|---|---|---|
| Every Python package in the build brings its licence text | `packaging/pyinstaller/recipe.py` collects them and stops the build if one is missing; afterwards it compares the package with the list | **Met** |
| Licences are compatible with GPL version 3 | MIT, BSD, Apache-2.0, PSF, MIT-CMU and similar; LGPL-3.0 for Qt. PyInstaller's start-up program has an exception for built programs | **Met**, as far as the licence files say |
| Libraries inside the packages | PyArrow, Pillow and NumPy describe theirs in their own licence files, which are included | **Met** |
| Python | The licence file of the Python installation is included | **Met** |
| OpenSSL 3.0.21 and ncurses 6.5, which come with Python | Their licence files, taken on 2026-12-20 from the projects' own repositories at these versions, are beside Python's. The OpenSSL text is identical to the one on openssl-library.org. When Python changes, compare the versions again | **Met** (macOS); check the versions in the Windows build |
| Smaller libraries built into Python's own files | `Python-INCLUDED-SOFTWARE.txt` is the page "History and License" of Python's documentation, from the repository of Python at version 3.13.15 (2026-12-20). It covers Expat, libmpdec, mimalloc and others. liblzma is in the public domain, as Pillow's licence file says | **Met**, except for the next line |
| HACL\*, BLAKE2 and SQLite, inside Python, not named on that page | `HACL-BLAKE2-SQLite.txt`: the MIT licence of HACL\* and the public-domain dedication of BLAKE2, from Python's source at 3.13.15, and SQLite's own copyright page (2026-12-20). Python's macOS installer builds SQLite 3.50.4, which matches the build | **Met** (macOS); the Windows build of Python may contain other libraries |
| Fonts | DejaVu and STIX with their licences. The DejaVu licence allows copying and distributing the font with its notice. It does not mention documents that contain it | **Met**; usual practice, not reviewed by a lawyer |
| R and its packages | Not included. mvtnorm is GPL-2 only, so this table must be extended if R is ever bundled | **Met** |
| Icon | Drawn for this project | **Met**; the owner may want a final one |
| Example data | Invented for this project; not in the package | **Met** |

## Steps for a release

1. Build with `packaging/pyinstaller/pyr-stateplot.spec`.
2. Run `python packaging/pyinstaller/recipe.py "<package>"`. It must say OK.
3. Open Help › Third-party Notices in the built program and click Show Licence Files.
4. Replace a Qt library in a copy of the **signed** build, sign the copy again as the notice says, and start it.
5. Tag the commit the build was made from, and put the source of that tag, of Qt and of Qt for Python next to the download.
6. Repeat the list on Windows. The folder named in the Qt notice, `_internal\PySide6`, has not been checked there.
7. Update the dates and states above.
