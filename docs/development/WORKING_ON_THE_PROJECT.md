# Working on PyR stateplot

For developers and coding assistants. This text was the project's README until 2026-12-20; statements about the early state of the workspace were removed.

## Read these first

1. [`CLAUDE.md`](../../CLAUDE.md): scientific-integrity, architecture and safety rules.
2. [`docs/PROJECT_STATE.md`](../PROJECT_STATE.md): the current milestone, what is implemented and what is open.
3. [`docs/architecture/ARCHITECTURE_OVERVIEW.md`](../architecture/ARCHITECTURE_OVERVIEW.md) and the ADRs beside it.
4. [PRD v1.0](../product/PRD_v1.0_Scientific_Analysis_Studio.md), [PRD v1.1](../product/PRD_v1.1_Prototype_Implementation_Specification.md) and the [Release 1 scope](../product/MVP_RELEASE_SCOPE_PROPOSAL.md).
5. [`docs/research/CLAUDE_START_HERE.md`](../research/CLAUDE_START_HERE.md): research handoff and source-access limits.
6. [Development setup](README.md) and [how to test](../testing/README.md).

## Boundaries

- [`reference_groups.csv`](../../prototype_data/reference_groups.csv) is synthetic test data only. It is not evidence of scientific validity.
- [`datasets_catalog.json`](../research/datasets_catalog.json) lists candidates, not approved data. Do not download, keep or bundle one until its rights, provenance and version are checked and the owner has approved it.
- A scientific feature is not **Verified** until its deterministic tests and an applicable, lawful, source-linked validation with real data are documented and reviewed.

## What we are developing

PyR stateplot is intended to be a cross-platform, GUI-first scientific analysis and publication-graphics application for researchers across disciplines. Its goal is context-appropriate, high-quality statistics and graphics informed by reviewed scientific evidence—not a universal claim that one method or graph is always “best.” The product is not biology-only, and routine workflows should not require users to code.

The differentiator to investigate and prove is a traceable workflow from original data and explicit study design, through validated analysis and diagnostics, to editable graphs, publication figures and reports. The product should explain recommendations, assumptions, limitations and alternatives; preserve provenance; and keep statistical computation separate from graph rendering and figure layout. What is implemented is in `docs/PROJECT_STATE.md`. Before claiming novelty, compare existing GUI/statistics and graphics tools and document why a new product is needed rather than extending an existing one.

### Evidence and method development

- Build a traceable chain from each research source to its claim, applicability and limits, then to a requirement, implementation decision, test and review status. A citation or accessible PDF is not evidence that the paper was read; record whether review was full or partial and which sections were checked.
- Treat the papers access checklist as an access ledger, not a finished literature review. Consult its latest dated status and `docs/research/open_access_sources.json`; do not rely on earlier superseded snapshots or present unread/partially reviewed sources as fully reviewed.
- Define each statistical method by its scientific question, estimand, supported designs and independent units, assumptions, missing/censored-data behavior, effect sizes and uncertainty, diagnostics and their limits, multiplicity handling, alternatives and known failure cases. Do not automate method choice from one diagnostic or a simplistic pass/fail rule.
- Validate calculations with deterministic synthetic tests, trusted numerical references or independent implementations, and applicable real-study cases. Keep execution success separate from scientific review. Report mismatches and limitations; resolve or qualify them and rerun after changes.
- Keep graphics templates editable, versioned and linked to source data and saved analysis results. Document the template's purpose, data mapping, design applicability, aggregation, uncertainty, scales/units, accessibility, export behavior, evidence, limitations and alternatives. Review visual correctness as well as appearance.

### Data coverage and rights

Use complementary evidence layers: synthetic fixtures for deterministic tests; certified reference data for numerical accuracy; and legally usable, publication-linked real datasets for applied validation. Keep the real-data acceptance suite separate from routine synthetic tests. Map each real-data case to its scientific domain, design, method, data scale, expected output and limitations.

The catalog contains research candidates and explicit coverage gaps, not a ready-made dataset bundle. Public availability, a DOI, a paper license, or a software-repository license does not by itself grant rights to redistribute the dataset. For every candidate, verify its own terms, provenance, version, citation and integrity before download or use; obtain required approval before retaining or bundling it. Preserve original sources and report dataset citations and versions with results.

### Open-source credit and publication direction

- The project licence is **GPL-3.0-or-later** (owner decision 2026-12-11; `LICENSE`, ADR-015). Before public distribution, still review Qt/PySide6 distribution obligations, dependencies, fonts/icons and every dataset separately.
- Once authorized, build an open, sustained development history with releases, tests/CI, installation and user documentation, contribution/support guidance, and feedback from researchers outside the core team. Record meaningful human contributions and affiliations accurately; add ORCIDs and version-specific citation metadata when authorship is settled.
- Plan for a `CITATION.cff` and an archived DOI for each released version. Reports and papers should identify the exact PyR stateplot version, dataset version, method, engine/runtime and configuration used.
- JOSS and the Journal of Statistical Software are possible future venues, not promised outcomes. Check their current author rules at submission time. JOSS currently expects an OSI-approved license, a sustained public development history (at least six months), evidence of actual research use, and an AI-use disclosure when applicable. JSS's current submission guidance specifies GPL-2, GPL-3 or a GPL-compatible software license. Venue fit and acceptance depend on a working, tested contribution and evidence—not the size of the bibliography or the ambition of the roadmap.
