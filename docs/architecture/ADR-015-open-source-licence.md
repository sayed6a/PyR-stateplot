# ADR-015 — Open-source licence: GPL-3.0-or-later

- **Status:** Accepted (product owner decision, 2026-12-11). Supersedes ADR-011.
- **Date:** 2026-12-11
- **Owners:** Product owner (OD-6)
- **Related requirements:** PRD v1.1 §5.4, §7; README "Open-source credit and publication direction"; ADR-001 condition 3; audit OD-6

## Context
ADR-011 kept the repository "all rights reserved" while the prototype was built. The owner has now decided that PyR stateplot will be **fully open source** and chose the licence. The README names two possible publication venues: JOSS, which expects an OSI-approved licence, and the Journal of Statistical Software, which asks for GPL-2, GPL-3 or a GPL-compatible licence.

## Options considered
- **GPL-3.0-or-later (chosen):** copyleft. Anyone who distributes a changed version must publish its source under the same terms, so the program stays open. The same licence family as R.
- **Apache-2.0 or MIT:** permissive. Anyone may reuse the code, including in closed products.
- **MPL-2.0:** file-level copyleft. It can be combined with closed code, including closed plugins.

## Decision
- The project's own code and documentation are licensed under the **GNU General Public License, version 3 or (at your option) any later version** (SPDX `GPL-3.0-or-later`).
- **Copyright line:** "Copyright (C) 2026 Sayed Abdullah and PyR stateplot contributors".
- `LICENSE` holds the unchanged licence text from the Free Software Foundation: `https://www.gnu.org/licenses/gpl-3.0.txt`, downloaded with the owner's approval on 2026-12-11, 674 lines, SHA-256 `3972dc9744f6499f0f9b2dbf76696f2ae7ad8af9b23dde66d6af86c9dfb36986`. Its wording was checked word for word against the separate copy shipped with the Rust toolchain.
- The copyright and licence notice is in the README's "Licence" section.
- `pyproject.toml` declares `GPL-3.0-or-later`, and so do the Tauri spike's `Cargo.toml` and `package.json`.
- The About box and `pyr-stateplot --version` show the copyright, state that there is no warranty, and say where to read the licence. These are the "Appropriate Legal Notices" of GPLv3 §0.

## Compatibility of current dependencies (declared licences; not legal advice)

| Component | Licence | With GPL-3.0-or-later |
|---|---|---|
| PySide6 / Qt | LGPL-3.0 (or GPL) | Compatible. An LGPL library may be used by a GPL program |
| pyarrow | Apache-2.0 | Compatible with GPLv3. It is not compatible with GPLv2-only, which is one reason for "3 or later" rather than "2" |
| NumPy, SciPy, pandas, Polars, Matplotlib, openpyxl, pydantic | BSD, MIT or PSF-style permissive | Compatible |
| R and jsonlite | GPL-2 or GPL-3; MIT | R runs as a separate program and is not bundled. Compatible if bundled later, with R's own source obligations |
| DejaVu Sans font (embedded in exported PDFs, from Matplotlib) | Bitstream Vera-style free licence | Fonts embedded in output documents do not change the output's licence; to be confirmed in the release review |
| Tauri spike only: Rust crates and npm packages, including MPL-2.0 ones | MIT, Apache-2.0, BSD, MPL-2.0 and others | Compatible: MPL-2.0 allows combination with GPL code unless a file says otherwise. This was not checked file by file |

## Consequences
- **Outputs belong to users.** Graphs, figures, reports and data that users make are their own. The GPL covers the program, not what it produces.
- **Plugins** (PRD v1.0 §14): plugins loaded into the application process are likely to be treated as part of the program and would need a GPL-compatible licence. Plugins in separate processes that talk through a defined protocol are less clearly bound. The plugin milestone must state the policy.
- **Reusing others' code:** GPL- and LGPL-licensed code can be reused with attribution. AGPL-3.0 code may be combined under GPLv3 §13, but those parts keep their AGPL terms, so reuse needs a deliberate decision. Permissively licensed code can be reused with its notices.
- **Contributions:** they come in under the same licence. Whether to ask contributors for a Developer Certificate of Origin sign-off is a later decision, needed once outside contributions start.
- **ADR-001 condition 3 becomes narrower.** The question is no longer which distribution model Qt permits. It is a compliance checklist for each release:
  - Qt is linked dynamically and can be replaced by the user.
  - Qt's licence texts and notices are included.
  - Qt's source, or a written offer of it, is provided for bundled Qt libraries.
  - The terms of any app store used allow all of this.
- **Not done by this decision:** publishing the repository, creating a remote, or adding licence headers to each source file. Each of these is a separate step.

## Risks and mitigations
| Risk | Mitigation |
|---|---|
| A dependency is added whose licence is not GPL-compatible | The dependency review (CLAUDE.md §6) checks GPL-3.0 compatibility before anything is added |
| Licence values in `THIRD_PARTY_NOTICES.md` are only as declared | Review them against the shipped licence files before the first release |
| Real datasets carry their own terms | They stay outside the repository (`validation_data/` is Git-ignored) unless each one's terms allow redistribution (CLAUDE.md §4.12) |

## Revisit triggers
- A dependency or plugin need that GPL-3.0 cannot accommodate.
- An outside contributor or institution that asks for different terms.
- Release preparation, for the final notice review.

## Update, 2026-12-20

- The checklist for each release is `docs/release/LICENCE_CHECKLIST.md`. The packaging recipe collects the licence text of every part and stops if one is missing.
- The README was rewritten for users. Its section "Open-source credit and publication direction" is now in `docs/development/WORKING_ON_THE_PROJECT.md`.
