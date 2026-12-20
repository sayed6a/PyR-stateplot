# Claude handoff — PyR stateplot research and prototype

## Read these first

1. [`../../CLAUDE.md`](../../CLAUDE.md) — permanent product and engineering constraints.
2. [`../product/PRD_v1.0_Scientific_Analysis_Studio.md`](../product/PRD_v1.0_Scientific_Analysis_Studio.md) — product goal and MVP.
3. [`../product/PRD_v1.1_Prototype_Implementation_Specification.md`](../product/PRD_v1.1_Prototype_Implementation_Specification.md) — prototype workflow and P0–P8 exit gates.
4. [`../audit/REPOSITORY_AUDIT.md`](../audit/REPOSITORY_AUDIT.md) and [`../audit/PRD_CONFLICTS_AND_OPEN_DECISIONS.md`](../audit/PRD_CONFLICTS_AND_OPEN_DECISIONS.md) — current baseline and unresolved owner decisions.
5. [`RESEARCH_LANDSCAPE_AND_BUILD_PLAN.md`](RESEARCH_LANDSCAPE_AND_BUILD_PLAN.md) — curated research plan and repository inventory.

## Scope and trust boundaries

- The project is currently a documentation/research workspace, not a functioning application repository. Do not claim features are implemented.
- `../../prototype_data/reference_groups.csv` is deterministic synthetic test data copied from PRD v1.1 §12.2. It is not empirical evidence.
- `../../prototype_data/reference_groups_expected.json` contains expected fixture values for tests only. Never return these values as a runtime analysis result; calculate from the CSV using the declared statistical engine.
- `open_access_sources.json` has two parts. `user_supplied_full_text` lists eight papers the user supplied on 2026-11-13 that were read (one only partially, by OCR); each entry states its review coverage and licence. `references` is still a link-only index. For `references`, a link was identified, but no full text was downloaded or reviewed. Open the linked text, verify the relevant claims, and record its license/version before relying on or reproducing it.
- Do not use sources in [`PAPERS_FOR_USER_ACCESS_CHECK.md`](PAPERS_FOR_USER_ACCESS_CHECK.md) unless the user supplies the document or legal access is independently confirmed. Automated HTTP errors alone do not prove a paywall.
- No external empirical dataset is approved for bundling or present in the repository: its license, provenance and redistribution terms have not been verified. Do not fetch or add study data without confirming those conditions. The planned real-data validation corpus is separate from deterministic synthetic tests; see [`datasets_catalog.json`](datasets_catalog.json). A feature must not be called scientifically Verified without an applicable real-data case and recorded, source-linked review, or an explicit evidence-gap statement.
- Never copy complete articles, paywalled text, figures, or datasets into the project merely because a metadata page or abstract is visible.

## Required behavior from the coding agent

Start by describing the exact task, dependencies, and likely files. Follow the project prompts one milestone at a time and stop at each gate. The audit lists open decisions before P0; do not initialize Git, install dependencies, create a remote, select a product license, or claim macOS-only exception approval without the owner's required authorization. No code change should silently resolve an audit/PRD conflict.

For any statistical feature:

- Keep independent experimental units distinct from row count, sampling units, observational units and technical replicates.
- Preserve source files and capture checksums for managed files.
- Do not silently drop, impute, transform, convert units, or change assumptions.
- Store method, dataset version, configuration, engine/runtime, diagnostics and warnings.
- Keep execution status separate from scientific review status.
- Link graph annotations to saved result/revision objects; graph rendering must not rerun tests.
- Validate numerical output against deterministic fixtures and a trusted independent reference with explicit tolerances.
- Before marking scientific analysis or graphics functionality Verified, validate it on an applicable, legally accessible real-data case. Compare against the published analysis or a trusted independent implementation where the methods/settings permit; document discrepancies, limitations, improvements and reruns in a cited report. Keep these cases in the separate scientific acceptance/release suite, not in place of routine synthetic tests.

For research, graphics and templates:

- Do not treat coding or AI-generated explanations as scientific authority. Record the sources, applicability, limitations, alternatives and evidence review status behind recommendations.
- Evaluate how methods and visual practices adapt across scientific fields; do not generalize a single-domain paper without noting the scope.
- Keep graph and figure templates editable, versioned and linked to data/results. Record their intended use, mappings, assumptions, accessibility/output constraints, limitations and validation; never present a static example or fabricated result as a validated template.
- Distinguish a software repository's engineering patterns from scientific evidence for a method or visualization.

## Suggested immediate assignment for Claude

Review the audit and research handoff, report the unresolved P0 decisions and what approval is needed, then wait for authorization to execute P0. If the owner explicitly requests research-only work, extend the evidence register using only legal full-text access and clearly licensed data. Do not proceed to P1–P8 unless the preceding gate is satisfied or the owner approves a documented exception.

## Research status at 2026-11-13 (evening)

- `open_access_sources.json`: all 12 open-access entries have metadata and licence checked against Crossref and Europe PMC, and their legal full texts were retrieved. **Reviewed so far:** Lazic 2010 (partial, to Table 2) and Lord 2020 (full). **Retrieved but not yet reviewed:** Weissgerber 2015, Rougier 2014, Wickham 2014, Sandve 2013, Wilson 2017, Wilkinson 2016, Halchenko 2021, Virtanen 2020, Waskom 2021, Love 2019. Do not cite the unreviewed ones as evidence.
- User-supplied paper review coverage and access requests have changed through 2026-11-14; use the **latest dated status at the end of** [`PAPERS_FOR_USER_ACCESS_CHECK.md`](PAPERS_FOR_USER_ACCESS_CHECK.md), not earlier “still missing” snapshots.
- `repositories_catalog.json`: 15 repositories in the 2026-11-13 metadata snapshot plus eight graphics-development references checked 2026-11-15. The additions include versioned software citations where verified; this remains a source-selection review, not a code, security, compatibility or full license audit. See §7 of `RESEARCH_LANDSCAPE_AND_BUILD_PLAN.md` for the graphics coverage and citation guidance.
- `datasets_catalog.json`: nothing external is approved for bundling, and no external dataset is present in the repository. The candidate shortlist now includes UCI Iris/Wine Quality/Bike Sharing/Concrete Strength and a large/wide ElectricityLoadDiagrams case, airway RNA-seq (GSE52778), QIIME 2 Moving Pictures, R `sleepstudy`/Orange/ChickWeight/PlantGrowth/InsectSprays/survival examples, CDC NHANES and NIST StRD, mapped to planned and proposed tool families. These are candidates, not acquired or validated datasets; several source/data licences remain unresolved. See `planned_tool_data_coverage` and `known_gaps` in the catalog.
- McKinnon Reish et al. 2024 (PMID 39082810, PMC11337823) is free to read in PMC but Europe PMC does not flag it as open access; it has not been reviewed.
- Gap analysis (2026-11-13): no reviewed evidence yet for the MVP's own methods, assumption checking, multiplicity, software accuracy, missing data, outliers, units, colour, or non-biomedical fields. Verified-but-unread candidates are in `open_access_sources.json` (`gap_candidates_open_access`, `gap_candidates_standards`) and rows G1–G17 of `PAPERS_FOR_USER_ACCESS_CHECK.md`. No non-biomedical design source beyond Bolker 2009 has been identified.
- 2026-11-14: 25 more user files identified (12 listed sources incl. three books; see `user_supplied_identified_not_reviewed`), none read yet. The scratch copies of the 12 open-access full texts retrieved on 2026-11-13 were lost when the temporary folder was cleared and must be downloaded again before review. The user said they have a broadened article list to add; it had not been received.
- 2026-11-14 (later): reviewed and saved Rasch 2011, Leys 2013, Welch 1947 (by OCR; formulas not verified) and Delacre 2017 (open access; its published correction, doi:10.5334/irsp.661, not yet read). Next in the queue: Kruskal & Wallis 1952 and Mann & Whitney 1947 (both scanned), Bolker 2009, Appelbaum 2018, Wasserstein 2019, then the open-access backlog and the three books (method chapters first).
- 2026-11-14 (third pass): reviewed Bolker et al. 2009 (main article; supplements unread) and Wasserstein et al. 2019 (pages 2-6 of 20 only). Still unread from the user's files: Kruskal & Wallis 1952, Mann & Whitney 1947 (scanned), Appelbaum 2018, the Wilkinson front matter, Anderson 2005, the Stata bulletin, and the three books. The user's own `recent_broader_literature` section (nine entries) is metadata only.
- 2026-11-14 (fourth pass): reviewed Appelbaum et al. 2018 (pages 1-8 of 23, including the whole master table) and Mann & Whitney 1947 (by OCR; tables and higher-moment formulas not verified). Next: Kruskal & Wallis 1952 (39 scanned pages), then the open-access backlog.
- 2026-11-14 (fifth pass): reviewed Kruskal & Wallis 1952 by OCR (about 12 of 39 pages: sections 1-2 and 4). All listed journal papers the user supplied are now at least partly reviewed; remaining user files are the three books, the Wilkinson front matter, Anderson 2005 and the Stata bulletin. Next: re-download and read the open-access backlog.
- 2026-11-14 (sixth pass): five more user files received (Welch 1951, Tukey 1949, Shapiro & Wilk 1965, Dunnett 1955, Brown & Forsythe 1974). Welch 1951 and Brown & Forsythe 1974 are reviewed; Tukey 1949, Shapiro & Wilk 1965 and Dunnett 1955 are identified but unread. The current still-missing list is the last status section of `PAPERS_FOR_USER_ACCESS_CHECK.md`.
- 2026-11-14 (seventh pass): reviewed Tukey 1949 (full), Shapiro & Wilk 1965 (partial) and Dunnett 1955 (partial). KEY FINDING: Tukey 1949 is not the source of the Tukey HSD (studentized range) test used in P4; the correct sources (Tukey 1953 memorandum, Kramer 1956, Hayter 1984, all from memory and unverified) still need to be identified and obtained. All listed journal papers the user has supplied are now at least partly reviewed.
- 2026-11-14 (eighth pass): reviewed four open-access papers: Weissgerber 2015, Cumming/Fidler/Vaux 2007, ARRIVE 2.0 (2020), Makin & Orban de Xivry 2019. Recorded the Tukey HSD source check (`tukey_hsd_source_check`); Kramer 1956 needs the user's download, Hayter 1984 is free to read on Project Euclid.
- 2026-11-14 (latest Downloads check, through 23:33): seven additional listed papers were received (Holm 1979, Hayter 1984, Kramer 1956, Gelman & Stern 2006, McCullough 1998, Hurlbert 1984, Benjamini & Hochberg 1995); all are not yet reviewed. A further PDF is Keselman & Rogan 1977, a related Tukey-history paper, not Zimmerman 2004 and not the Tukey 1953 memorandum. Zimmerman 2004 remains missing. See the latest dated section of `PAPERS_FOR_USER_ACCESS_CHECK.md` and hashes in `open_access_sources.json`.
- 2026-11-14 (Downloads check through 23:51): eight further listed sources were received (Amrhein et al. 2019, Lane et al. 2009, Peng 2011, McCullough & Heiser 2008, Rubin 1976, Wickham 2010, Zimmerman 2004, and the full-length 693-page Wilkinson book); all are not yet reviewed. A same-title Drummond & Vowler paper from *Advances in Physiology Education* was also received, but it is a separate publication from the exact *Journal of Physiology* citation. The exact latter item and Tukey's 1953 memorandum remain missing. See the final dated status in `PAPERS_FOR_USER_ACCESS_CHECK.md`; hashes are in `open_access_sources.json`.
- 2026-11-15 (00:02): the exact Drummond & Vowler *Journal of Physiology* paper was added (3-page PDF; not reviewed). The Tukey (1953) memorandum / *Collected Works* source (G20) is now the only outstanding item in the paper access checklist. Its checksum is recorded under `user_supplied_downloads_2026_11_15` in `open_access_sources.json`.
- 2026-11-15: consolidated remaining-list update at the end of `PAPERS_FOR_USER_ACCESS_CHECK.md`. Only Tukey 1953 (G20) and, conditionally, Beall 1942 still need the user; 27 papers are directly accessible (see `direct_access_check_2026_11_15`). Corrected the Ho et al. 2019 preprint DOI to 10.1101/377978.
- 2026-11-15 (later): reviewed Kramer 1956, Holm 1979, Benjamini & Hochberg 1995, Zimmerman 2004 (full) and Hayter 1984 (partial, OCR). The multiplicity and Tukey-Kramer sources for P4 are now covered except Tukey 1953 (G20). Next group: Hurlbert 1984 and Eisner 2021 (design), then Wickham 2010, Crameri 2020, Rougier 2014 (graphics).
