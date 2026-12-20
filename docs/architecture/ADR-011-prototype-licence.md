# ADR-011 — Repository licence during the prototype

- **Status:** Superseded on 2026-12-11 by ADR-015 (GPL-3.0-or-later)
- **Date:** 2026-11-15
- **Owners:** Product owner (OD-6)
- **Related requirements:** PRD v1.1 §5.4, §7; README "Open-source credit and publication direction"; audit OD-6

## Context
PRD v1.1 lists a `LICENSE` file but names no licence. PySide6 is LGPL-3.0/GPL; possible future venues (JOSS, Journal of Statistical Software) require an OSI-approved or GPL-compatible licence.

## Decision
All rights reserved during the prototype (owner decision, 2026-11-15). `LICENSE` states that no licence is granted. `THIRD_PARTY_NOTICES.md` records intended dependency licences; the Qt/PySide6 distribution review remains open.

## Consequences
No public distribution of builds or source. Contributions from others need explicit agreement until a licence is chosen.

## Revisit triggers
Before any public repository, release, publication submission or external collaborator contribution.
