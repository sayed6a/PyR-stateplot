# PyR stateplot — Research landscape and build plan

**Prepared:** 2026-11-13  
**Purpose:** Turn the project specifications into an evidence-led development and literature plan.  
**Status:** Research brief; not an implementation claim, systematic review, or architecture approval.

## 1. Product goal found in the directory

PyR stateplot is intended to be a cross-platform, GUI-first scientific data analysis and publication-figure application for researchers across disciplines. Its differentiator is not simply “make plots”: it is to preserve the chain from original files and experimental design through validated analysis, graphs, composed figures, reports, and portable project recovery. Ordinary workflows should not require scripting.

### Quality objective clarified by the product owner — 2026-11-15

The goal is to deliver the best available **context-appropriate** statistical analysis and publication graphics, supported by accumulated scientific knowledge rather than coding or AI skills alone. Research should identify what methods and designs can support, where they fail or have limited scope, how they adapt across disciplines, and which improvements are supported by evidence. Do not claim a universal “best” method or graphic.

The graphics ambition includes advanced, editable templates for scientific graphs and publication figures. A template is a versioned, structured starting point with applicability, assumptions, data roles, source/rationale, limitations, output constraints and review status—not a fixed screenshot or a substitute for analysis. Templates and statistical recommendations must preserve data/result lineage and remain open to user revision.

The authoritative detail is in [PRD v1.0](../product/PRD_v1.0_Scientific_Analysis_Studio.md) and [PRD v1.1](../product/PRD_v1.1_Prototype_Implementation_Specification.md). The latest [repository audit](../audit/REPOSITORY_AUDIT.md) says there is currently no application code, test suite, migrations, CI, Git repository, or project-state file; the directory contains specifications, prompts, and audit records. Therefore the immediate task is research/readiness, not building analysis features.

### Prototype proof and sequencing

The prototype acceptance workflow is: launch → create project → initialize SQLite and manifest → import a deterministic fixture while preserving its original → store a Parquet analysis copy → register columns and design → validate the design → run one-way ANOVA and Tukey HSD in a separate R process → validate/persist results → render and persist graphs → compose a two-panel figure → export → reopen/check integrity → archive/extract/reopen. The specified order is P0 through P8; P7 (Tauri comparison) follows the Python/Qt slice, and P8 produces the architecture decision. Do not treat the prototype as the full MVP or freeze the UI framework ahead of that decision.

## 2. Research scope and interpretation

“All research papers” is not a finite or reproducible deliverable for a broad, multidisciplinary product: indexes return evolving results, coverage differs, and many relevant subfields have their own methods and reporting standards. This brief is an **annotated, prioritized starter bibliography**, not an exhaustive systematic review. It highlights foundational, peer-reviewed work with direct implications for requirements and implementation. A PRISMA-style search should be commissioned later for specific methods or domains, with inclusion criteria and a cutoff date.

“Gold standard” below means an established reference project, standard, or widely cited methods paper worth studying; it is not a claim that the source is error-free, universally applicable, or suitable to copy. Repository recency is a single-date public GitHub API snapshot, not a security, quality, governance, or compatibility audit.

### Search and verification performed on 2026-11-13

- **PubMed:** searched for pseudoreplication/experimental-unit statistics and scientific visualization/raw-data presentation. PubMed exposes a free public search/API; broad All Fields queries are noisy, so the search result counts are not treated as evidence of relevance. A PubMed result for pseudoreplication surfaced the free PMC review by Eisner (2021), among others.
- **Google Scholar:** attempted a topical search; automated access returned a request-verification page, not usable result records. Use the linked manual query below in a browser.
- **Google Search:** attempted a topical query; the fetch was redirected to a JavaScript/verification response, not usable result records. Do not claim Google results were reviewed.
- **Crossref:** queried title metadata for several papers (including FAIR, JASP, DataLad, Matplotlib, SuperPlots and Greenland et al.). Some requests were rate-limited; DOI links in the bibliography are the persistent resolution links. DOI metadata was not used as a substitute for reading every full text.
- **OpenAlex:** queried its works API as a discovery/indexing source; results are for discovery, not validation of paper quality or access rights.
- **Broader-statistics update:** Crossref/OpenAlex metadata and publisher or repository landing pages were checked for the additional references in §4.E. Some pages blocked automated retrieval; those entries are marked as metadata-only or preprint/publisher-link access, not as full-text reviews.
- **GitHub:** checked public repository API metadata for representative projects; selected repositories were not archived at check time and recent pushes were observed for JASP, jamovi, SciPy, pandas, Matplotlib, seaborn, PyQtGraph, Apache Arrow, PsychoPy, DataLad and ggplot2. See §7. Search results can include irrelevant or low-quality repositories; only repositories identified by their canonical upstream URL are listed.
- **User-supplied papers (added 2026-11-13):** eight papers from the access-check list were supplied by the user and read. Their review coverage, licence notes, paraphrased findings and milestone relevance are in [`open_access_sources.json`](open_access_sources.json) under `user_supplied_full_text`. Where a status in the tables below says the full text was not retrieved for one of those eight, the JSON entry supersedes it.

Manual searches:

- [Google Scholar: scientific visualization, reproducibility, graph design](https://scholar.google.com/scholar?q=scientific+data+visualization+reproducibility+graph+design+research)
- [Google: scientific visualization, pseudoreplication, reproducibility](https://www.google.com/search?q=peer+reviewed+scientific+data+visualization+pseudoreplication+reproducibility+paper)
- [PubMed: pseudoreplication and experimental design](https://pubmed.ncbi.nlm.nih.gov/?term=pseudoreplication+experimental+design+statistics)
- [PubMed: raw data and scientific visualization](https://pubmed.ncbi.nlm.nih.gov/?term=scientific+data+visualization+bar+graphs+raw+data)
- [OpenAlex works search](https://openalex.org/works)
- [Crossref search](https://search.crossref.org/)

## 3. What needs evidence before product decisions

| Priority | Evidence/research input required | Why it matters | First evidence source |
|---|---|---|---|
| P0 | Current OS, Python/R runtimes, dependency wheels, licenses, and reproducible environment | The prototype baseline contains candidate versions; the local audit reports version deviations and only macOS availability. | Actual resolver/install, runtime smoke tests, upstream release and license pages |
| P1 | Project identity, schema migration, file manifest, path rules, backup/recovery, and project portability | Metadata and files have separate commit/recovery boundaries; provenance is foundational. | SQLite docs, PRD schema, synthetic crash/reopen tests, W3C PROV-O |
| P2 | Import rules and scientific metadata: encoding, delimiter, decimal/date formats, type inference, missing/censored states, original preservation | Type coercion and missingness can alter scientific meaning. | Tidy Data, FAIR, source format specifications; adversarial CSV/XLSX fixtures |
| P3 | Mapping from columns/rows to experimental, sampling, observational and assignment units; pairing, nested/repeated measures, blocks and factors | Number of rows is not necessarily the independent sample size; prevent pseudoreplication. | Hurlbert, Lazic, Lord/SuperPlots; statisticians and discipline-specific guidance |
| P4 | Method contracts, assumptions, contrasts, effect sizes, uncertainty, missing-data policy, diagnostics, multiple comparisons, runtime and review state | A successful process is not evidence that a scientific conclusion is valid. | ASA statement, Greenland et al., method references, independent numerical implementations |
| P5 | Mapping semantics, graph defaults, showing observations/distributions, statistical annotation lineage, vector/raster export | Graphics must honestly represent the data and must not recompute results. | Cleveland & McGill; Rougier et al.; Weissgerber et al.; PRD graph contract |
| P6 | Archive contents, checksum scope, corruption detection, WAL/checkpoint policy, safe extraction | Portability and recoverability must be testable; external paths and archives are trust boundaries. | SQLite docs; ZIP/Parquet specifications; failure-injection tests |
| P7–P8 | Equivalent shell comparison, packaging burden, memory/startup/UI latency, licensing and Windows evidence | The choice is provisional and must be based on comparable evidence, not preference. | Same core/fixtures/tests/benchmarks for both shells; reviewed licenses |
| MVP onward | Method catalogue, user testing, accessibility, domain-specific import and reporting requirements | A general scientific core must not be designed around a single discipline or the initial ANOVA fixture. | Interviews with researchers/statisticians, usability studies, review by methods experts |

### Information to collect for every statistical method

Use a versioned method record with: scientific question and estimand; eligible outcome/predictor types; required unit/design structure; assumptions and what diagnostics can/cannot establish; exclusions and missing/censored-data behavior; model specification; effect size and uncertainty; multiplicity procedure; boundary/edge cases; numerical reference examples; engine and package versions; interpretation limits; known alternatives; and review status. Keep method recommendation explainable and editable; do not make a normality-test p-value a one-step method selector.

### Evidence record for graphics and templates

For each graphic recommendation or template, record its communication purpose, audience, data/design applicability, mappings and aggregation, uncertainty representation, scale and unit choices, color/accessibility considerations, panel/layout behavior, export capabilities, source or design rationale, limitations, alternatives and review status. Test output for geometry, text/font behavior, clipping, rasterization, physical size, resolution and renderer/version. A template is accepted as evidence-informed only after applicable users or methods/graphics reviewers assess it; an attractive example alone is not validation.

### Reference-data plan

1. Keep the v1.1 18-unit CSV immutable as a **computational integration fixture**, not as evidence of realistic data or assumptions. Store the source and expected output separately; use tolerances on numerical values.
2. Add small deterministic malformed variants (duplicate IDs, unknown factor level, invalid numeric value, missing outcome, unequal group sizes, empty data) without mutating the canonical fixture.
3. Add design fixtures that differ in independent unit, technical replicates, pairing, blocks, nesting, repeated measures and missing/censored statuses. Assert validation messages and unit counts.
4. For numerical methods, maintain independent trusted reference outputs and provenance for each fixture. For nonlinear regression, use NIST Statistical Reference Datasets. Use package-provided data only after documenting source/license and expected method settings.
5. Add a separate, legally cleared real-data validation corpus alongside—not instead of—the synthetic fixtures. Before a scientific analysis or graphics feature is marked **Verified**, run an applicable real-data case and document its evidence, limitations and review. Compare PyR with the study's published analysis or a trusted independent implementation when methods and settings are sufficiently specified; for graphics, assess the data/design mapping and source-figure objectives without copying restricted figures. Record discrepancies, missing analyses, limitations and proposed improvements, implement accepted improvements, then rerun the case. A successful process exit alone is not validation.
6. Diversify cases across life/health sciences, ecology/agriculture/environment, physical/engineering sciences, social/behavioral research and economics/public policy as suitable sources are cleared. Include published surveys with their sampling design, weights, strata, clusters and primary sampling units when the data and terms allow. Use evidence tiers: (A) reproducible data, method/settings and reference outputs; (B) data and published results but incomplete reproduction details; (C) data and a source publication without a usable analysis reference. State each case's tier and do not use B/C to claim exact numerical reproduction.
7. For each case, record source paper/report and dataset citation/identifier, version, rights/access terms, checksum, data dictionary, unit/design mapping, analysis code/settings, software/runtime versions, reference output locations, tolerances, PyR outputs, comparison, findings, generated report and scientific review status. Preserve lineage and cite the data in reports. Keep confidential or identifiable participant data out unless lawful basis and safeguards are explicitly approved.
8. Keep the corpus out of routine synthetic unit tests. Use it in a documented scientific acceptance/release suite before verification; routine CI may include only legally cleared, pinned cases suited to its environment. Public accessibility is not redistribution permission. The current catalog has no external data approved for bundling; do not download or add study data until its terms, provenance and approval are confirmed.

Open data discovery: [NIST Statistical Reference Datasets](https://www.itl.nist.gov/div898/strd/), [R datasets index](https://stat.ethz.ch/R-manual/R-devel/library/datasets/html/00Index.html), [UCI Machine Learning Repository](https://archive.ics.uci.edu/), [Zenodo](https://zenodo.org/), [Harvard Dataverse](https://dataverse.harvard.edu/), [Dryad](https://datadryad.org/), [OSF](https://osf.io/), [OpenML](https://www.openml.org/), and discipline-specific registries. These are discovery sources, not blanket permission to access, retain or redistribute data. The criteria and current candidate decisions are tracked in [`datasets_catalog.json`](datasets_catalog.json).

### Candidate data-to-tool coverage — 2026-11-15

The existing PRD names 15 statistical modules and 13 long-term graph categories. The dataset catalog now maps source-linked real-data **candidates** to those planned capabilities and separately marks new specialist areas for owner prioritization. This is a research shortlist, not a claim that the datasets have been acquired, approved for redistribution, or scientifically validated in PyR.

| Planned or proposed capability | Candidate real data | Scale and current limit |
|---|---|---|
| Descriptive summaries, distributions, variance, regression and multivariable graphics | UCI Iris, Wine Quality and Concrete Strength; NIST StRD for certified numerical references | Mostly small/short; UCI records report CC BY 4.0, but files still need pinning, checksum and owner approval. Iris differs from Fisher's published values; Wine Quality's page count must be reconciled against both files. |
| Two-/multiple-group comparisons, counts and multiple comparisons | R `PlantGrowth` and `InsectSprays`; paired airway treatment data; NHANES; NIST StRD for certified computation | Small; package data rights and exact published outputs need review. The published transformation example in `InsectSprays` must never be applied silently; NIST is not an applied-science case. |
| Repeated measures and mixed effects | `sleepstudy`; Orange and ChickWeight growth; airway treatment counts | Small; original analysis, source-data rights and exact settings still need review. Preserve subjects/chicks/trees/cell lines as units. |
| Growth curves and nonlinear fitting | Orange trees and ChickWeight growth are small real longitudinal cases | A real microbial plate-reader treatment/control dataset remains a gap. The `growthcurver` vignette's example input is simulated, so it is not evidence for the real-data corpus. |
| Animal and clinical survival | Rat litter-matched tumor data; Mayo PBC survival data | Small; censoring, treatment assignment, litter dependence, mixed randomized/observational cohorts and data reuse terms require review. |
| RNA-seq differential expression | Himes et al. airway smooth-muscle counts, GEO GSE52778, with Bioconductor analysis vignette | Few biological samples but high-dimensional counts. Article and package licences do not automatically settle GEO/data redistribution rights. RNA-seq is a proposed specialist capability, not a named PRD module. |
| Microbiome frequency and alpha/beta diversity | QIIME 2 Moving Pictures tutorial subset | Short tutorial subset with repeated sites/timepoints; its old documentation is superseded and its dataset reuse terms remain unresolved. Requires specialist methods review. |
| Complex surveys, frequency tables and design-based variance | R `InsectSprays`; CDC NHANES cycle/component files and official analysis tutorials | Small R counts; medium per selected NHANES file set. No exact NHANES cycle/article combination is pinned. Survey inference needs weights, strata, primary sampling units and design-aware variance. |
| Temporal/count regression and multiple predictors | UCI Bike Sharing; UCI ElectricityLoadDiagrams20112014 | Bike Sharing is medium (17,389 observations); ElectricityLoadDiagrams is large/wide (UCI reports 370 client series × 140,256 time points; 678.1 MB text file). Both UCI pages list CC BY 4.0. Electricity data need timestamp/DST/units validation and currently lack a matched published analysis reference. Neither is randomized treatment-by-time evidence. |
| Cross-domain science and engineering | UCI Wine Quality and Concrete Strength | Small/short chemistry, food science and materials cases with published source papers and dataset-level CC BY 4.0 notices. |
| Bayesian methods, power/sample size and meta-analysis | No selected case yet | Open gap: select source and method-matched reference cases. |
| Large-scale performance | UCI ElectricityLoadDiagrams20112014 (candidate only) | Rights are listed as CC BY 4.0 by UCI, but no file is pinned, checksummed or approved for bundling. Benchmark bytes, rows, columns, matrix cells/sparsity, memory and runtime rather than sample count alone. |

Use provisional small/short, medium and large corpus labels; they are not performance promises or definitions of independent *n*. For each case, record the actual file sizes and shape, source/version, licence, design mapping, reference analysis and graph targets. Kaggle and similar sites are discovery channels only: inspect each dataset's own terms, provenance and citation. Do not download or bundle any candidate until its rights and source have been checked and the required owner approval is recorded.

## 4. Prioritized literature and reporting guidance

This curated list is mostly peer-reviewed research/software papers, with commentaries and reporting guidelines explicitly labelled rather than presented as empirical studies. Links resolve to DOI landing pages unless noted. Check the publisher or repository page for free full text and reuse license; a PubMed record or abstract does not itself grant full-text redistribution rights.

### A. Experimental design, independent units, and interpretation

1. **Hurlbert, S.H. (1984).** “Pseudoreplication and the design of ecological field experiments.” *Ecological Monographs*, 54(2), 187–211. [DOI: 10.2307/1942661](https://doi.org/10.2307/1942661). Foundational explanation that repeated observations/subsamples do not create independent experimental units. Use to ground the unit hierarchy and design warnings; do not import ecology-specific assumptions as universal.
2. **Lazic, S.E. (2010).** “The problem of pseudoreplication in neuroscientific studies: is it affecting your analysis?” *BMC Neuroscience*, 11, 5. [DOI: 10.1186/1471-2202-11-5](https://doi.org/10.1186/1471-2202-11-5) · [PubMed](https://pubmed.ncbi.nlm.nih.gov/20074371/) · [PMC full text](https://pmc.ncbi.nlm.nih.gov/articles/PMC2817684/). Directly relevant to hierarchical experimental units and model choice; free full text.
3. **Lord, S.J. et al. (2020).** “SuperPlots: Communicating reproducibility and variability in cell biology.” *Journal of Cell Biology*, 219(6), e202001064. [DOI: 10.1083/jcb.202001064](https://doi.org/10.1083/jcb.202001064) · [PMC full text](https://pmc.ncbi.nlm.nih.gov/articles/PMC7265319/). Shows plotting nested cell-level and experiment-level data; a useful discipline-specific case study for displaying data levels without treating cells as independent replicates.
4. **McKinnon Reish, H. et al. (2024).** “A host of issues: pseudoreplication in host-microbiota studies.” *Applied and Environmental Microbiology*, 90(8), e01033-24. [DOI: 10.1128/aem.01033-24](https://doi.org/10.1128/aem.01033-24) · [PubMed](https://pubmed.ncbi.nlm.nih.gov/39082810/). Recent example of discipline-specific pseudoreplication; useful for gathering adversarial design examples, not as the only model.
5. **Jensen, S.M. et al. (2018).** “Experimental design matters for statistical analysis: how to handle blocking.” *Pest Management Science*, 74(3), 523–534. [DOI: 10.1002/ps.4773](https://doi.org/10.1002/ps.4773) · [PubMed](https://pubmed.ncbi.nlm.nih.gov/29064623/). Supports representing blocking explicitly and showing that ignoring design can change the analysis.

### B. Statistical inference, uncertainty, and reporting

6. **Wasserstein, R.L. & Lazar, N.A. (2016).** “The ASA’s Statement on p-Values: Context, Process, and Purpose.” *The American Statistician*, 70(2), 129–133. [DOI: 10.1080/00031305.2016.1154108](https://doi.org/10.1080/00031305.2016.1154108). Essential guardrail against presenting a thresholded p-value as the complete result.
7. **Greenland, S. et al. (2016).** “Statistical tests, P values, confidence intervals, and power: a guide to misinterpretations.” *European Journal of Epidemiology*, 31, 337–350. [DOI: 10.1007/s10654-016-0149-3](https://doi.org/10.1007/s10654-016-0149-3) · [PubMed](https://pubmed.ncbi.nlm.nih.gov/27209009/). Supports careful result wording, uncertainty display and warnings.
8. **Amrhein, V., Greenland, S. & McShane, B. (2019).** “Scientists rise up against statistical significance.” *Nature*, 567, 305–307. [DOI: 10.1038/d41586-019-00857-9](https://doi.org/10.1038/d41586-019-00857-9). A debate/commentary, not a replacement statistical method; informs presentation language and configurable interpretation.
9. **Gelman, A. & Stern, H. (2006).** “The Difference Between ‘Significant’ and ‘Not Significant’ is not Itself Statistically Significant.” *The American Statistician*, 60(4), 328–331. [DOI: 10.1198/000313006X152649](https://doi.org/10.1198/000313006X152649). Useful for contrast/result views; avoid significance-star comparisons as inference.
10. **Benjamini, Y. & Hochberg, Y. (1995).** “Controlling the False Discovery Rate: A Practical and Powerful Approach to Multiple Testing.” *Journal of the Royal Statistical Society: Series B*, 57(1), 289–300. [DOI: 10.1111/j.2517-6161.1995.tb02031.x](https://doi.org/10.1111/j.2517-6161.1995.tb02031.x). Core reference when implementing false-discovery-rate correction; the app must make the chosen comparison family and adjustment explicit.
11. **Welch, B.L. (1951).** “On the comparison of several mean values: an alternative approach.” *Biometrika*, 38(3–4), 330–336. [DOI: 10.1093/biomet/38.3-4.330](https://doi.org/10.1093/biomet/38.3-4.330). Reference for unequal-variance comparisons; include only when implementation is validated.
- **Tukey, J.W. (1949).** “Comparing individual means in the analysis of variance.” *Biometrics*, 5(2), 99–114. [DOI: 10.2307/3001913](https://doi.org/10.2307/3001913). The primary classical reference for Tukey’s honestly significant difference procedure used in the P4 prototype.
12. **Shapiro, S.S. & Wilk, M.B. (1965).** “An analysis of variance test for normality (complete samples).” *Biometrika*, 52(3–4), 591–611. [DOI: 10.1093/biomet/52.3-4.591](https://doi.org/10.1093/biomet/52.3-4.591). A test reference, not justification for automatic method selection from a normality p-value.
13. **Lang, T.A. & Altman, D.G. (2015).** “Basic statistical reporting for articles published in biomedical journals: the ‘Statistical Analyses and Methods in the Published Literature’ or the SAMPL Guidelines.” In *Science Editors’ Handbook*. [Open SAMPL guideline](https://www.equator-network.org/reporting-guidelines/sampl/). Use as a reporting checklist example; it is biomedical-oriented and should be adapted to a general-science product.
14. **Cumming, G. (2014).** “The New Statistics: Why and How.” *Psychological Science*, 25(1), 7–29. [DOI: 10.1177/0956797613504966](https://doi.org/10.1177/0956797613504966). Supports estimates, intervals and transparent uncertainty as first-class outputs.

### C. Scientific visualization and figure design

15. **Cleveland, W.S. & McGill, R. (1984).** “Graphical Perception: Theory, Experimentation, and Application to the Development of Graphical Methods.” *Journal of the American Statistical Association*, 79(387), 531–554. [DOI: 10.1080/01621459.1984.10478080](https://doi.org/10.1080/01621459.1984.10478080). Foundational perceptual evidence for visual encodings; informs sensible defaults and accessibility tests.
16. **Weissgerber, T.L. et al. (2015).** “Beyond Bar and Line Graphs: Time for a New Data Presentation Paradigm.” *PLOS Biology*, 13(4), e1002128. [DOI: 10.1371/journal.pbio.1002128](https://doi.org/10.1371/journal.pbio.1002128) · [Free full text](https://journals.plos.org/plosbiology/article?id=10.1371/journal.pbio.1002128). Promotes showing distributions and observations rather than relying only on summaries.
17. **Rougier, N.P., Droettboom, M. & Bourne, P.E. (2014).** “Ten Simple Rules for Better Figures.” *PLOS Computational Biology*, 10(9), e1003833. [DOI: 10.1371/journal.pcbi.1003833](https://doi.org/10.1371/journal.pcbi.1003833) · [Free full text](https://journals.plos.org/ploscompbiol/article?id=10.1371/journal.pcbi.1003833). Practical figure-design checklist for figure export and readable defaults.
18. **Lane, D.M. & others (2009).** “Designing Better Graphs by Including Distributional Information and Integrating Words, Numbers, and Images.” *Psychological Methods*, 14(3), 239–257. [DOI: 10.1037/a0016620](https://doi.org/10.1037/a0016620). Useful evidence on combining distributional information and annotations.
19. **Drummond, G.B. & Vowler, S.L. (2011).** “Show the data, don’t conceal them.” *Journal of Physiology*, 589(8), 1861–1863. [DOI: 10.1113/jphysiol.2011.205062](https://doi.org/10.1113/jphysiol.2011.205062). Concise commentary reinforcing raw-data visibility; not a universal graph catalogue.

### D. Reproducibility, data organization, provenance and software

20. **Wickham, H. (2014).** “Tidy Data.” *Journal of Statistical Software*, 59(10), 1–23. [DOI: 10.18637/jss.v059.i10](https://doi.org/10.18637/jss.v059.i10) · [Free article](https://www.jstatsoft.org/article/view/v059i10). Useful model for tabular data organization and transformations; do not force all matrices, images or domain data into a single tidy table.
21. **Peng, R.D. (2011).** “Reproducible Research in Computational Science.” *Science*, 334(6060), 1226–1227. [DOI: 10.1126/science.1213847](https://doi.org/10.1126/science.1213847). Motivates executable analysis records, data/code linkage and environment capture.
22. **Sandve, G.K. et al. (2013).** “Ten Simple Rules for Reproducible Computational Research.” *PLOS Computational Biology*, 9(10), e1003285. [DOI: 10.1371/journal.pcbi.1003285](https://doi.org/10.1371/journal.pcbi.1003285) · [Free full text](https://journals.plos.org/ploscompbiol/article?id=10.1371/journal.pcbi.1003285). Practical reproducible-workflow guidance.
23. **Wilson, G. et al. (2017).** “Good enough practices in scientific computing.” *PLOS Computational Biology*, 13(6), e1005510. [DOI: 10.1371/journal.pcbi.1005510](https://doi.org/10.1371/journal.pcbi.1005510) · [Free full text](https://journals.plos.org/ploscompbiol/article?id=10.1371/journal.pcbi.1005510). Directly useful for project layout, version control, automation and collaboration practices.
24. **Wilkinson, M.D. et al. (2016).** “The FAIR Guiding Principles for scientific data management and stewardship.” *Scientific Data*, 3, 160018. [DOI: 10.1038/sdata.2016.18](https://doi.org/10.1038/sdata.2016.18) · [Free full text](https://www.nature.com/articles/sdata201618). Grounding for findability, accessibility, interoperability and reuse; FAIR is not equivalent to open data or a specific schema.
25. **Stodden, V. (2010).** “Reproducible Research: Addressing the Need for Data and Code Sharing in Computational Science.” *Computing in Science & Engineering*, 12(5), 8–12. [DOI: 10.1109/MCSE.2010.113](https://doi.org/10.1109/MCSE.2010.113). Useful context for reproducible outputs and artifact sharing.
26. **Halchenko, Y. et al. (2021).** “DataLad: distributed system for joint management of code, data, and their relationship.” *Journal of Open Source Software*, 6(63), 3262. [DOI: 10.21105/joss.03262](https://doi.org/10.21105/joss.03262) · [Free article](https://joss.theoj.org/papers/10.21105/joss.03262). A paper-linked example of dataset/code provenance and distributed data management.
27. **Hunter, J.D. (2007).** “Matplotlib: A 2D Graphics Environment.” *Computing in Science & Engineering*, 9(3), 90–95. [DOI: 10.1109/MCSE.2007.55](https://doi.org/10.1109/MCSE.2007.55). Software paper for the PRD’s prototype renderer.
28. **Virtanen, P. et al. (2020).** “SciPy 1.0: Fundamental Algorithms for Scientific Computing in Python.” *Nature Methods*, 17, 261–272. [DOI: 10.1038/s41592-019-0686-2](https://doi.org/10.1038/s41592-019-0686-2) · [Free full text](https://www.nature.com/articles/s41592-019-0686-2). Software reference; SciPy should not be treated as a blanket validation oracle for every method.
29. **Waskom, M.L. (2021).** “seaborn: statistical data visualization.” *Journal of Open Source Software*, 6(60), 3021. [DOI: 10.21105/joss.03021](https://doi.org/10.21105/joss.03021) · [Free article](https://joss.theoj.org/papers/10.21105/joss.03021). Reference for statistical plotting and API design, not an automatic renderer choice.
30. **Love, J. et al. (2019).** “JASP: Graphical Statistical Software for Common Statistical Designs.” *Journal of Statistical Software*, 88(2). [DOI: 10.18637/jss.v088.i02](https://doi.org/10.18637/jss.v088.i02) · [Free article](https://www.jstatsoft.org/article/view/v088i02). Direct peer-reviewed GUI-statistics comparator.
31. **Peirce, J.W. et al. (2019).** “PsychoPy2: Experiments in behavior made easy.” *Behavior Research Methods*, 51, 195–203. [DOI: 10.3758/s13428-018-01193-y](https://doi.org/10.3758/s13428-018-01193-y). A mature cross-platform scientific desktop software case study; domain-specific to behavioral experiments.

### E. Broader statistical methods, diagnostics, and modern graphics

These additions broaden the starter list beyond the prototype’s one-way ANOVA. They are research leads, not a complete method catalogue or a recommendation to implement every method in the MVP.

32. **Sterne, J.A.C. et al. (2009).** “Multiple imputation for missing data in epidemiological and clinical research: potential and pitfalls.” *BMJ*, 338, b2393. [DOI: 10.1136/bmj.b2393](https://doi.org/10.1136/bmj.b2393) · [BMJ full text](https://www.bmj.com/content/338/bmj.b2393) · [PMC](https://pmc.ncbi.nlm.nih.gov/articles/PMC2714692/). A practical missing-data review. It supports explicit missingness policies and transparent reporting; it does **not** justify automatic imputation.
33. **Lakens, D. (2022).** “Sample Size Justification.” *Collabra: Psychology*, 8(1), 33267. [DOI: 10.1525/collabra.33267](https://doi.org/10.1525/collabra.33267). A framework for explaining sample-size choices; useful for planning/reporting support rather than promising a single universally correct power calculation.
34. **Jolliffe, I.T. & Cadima, J. (2016).** “Principal component analysis: a review and recent developments.” *Philosophical Transactions of the Royal Society A*, 374(2065), 20150202. [DOI: 10.1098/rsta.2015.0202](https://doi.org/10.1098/rsta.2015.0202) · [PMC full text](https://pmc.ncbi.nlm.nih.gov/articles/PMC4792409/). A broad review for a future multivariate-analysis track; PCA should remain distinct from confirmatory inference and its scaling choices must be explicit.
35. **Bürkner, P.-C. (2017).** “brms: An R Package for Bayesian Multilevel Models Using Stan.” *Journal of Statistical Software*, 80(1), 1–28. [DOI: 10.18637/jss.v080.i01](https://doi.org/10.18637/jss.v080.i01) · [Journal article and files](https://www.jstatsoft.org/article/view/v080i01). A software paper demonstrating flexible Bayesian multilevel model specification and model assessment; it is a future capability reference, not a validated PyR method contract.
36. **Bürkner, P.-C. (2018).** “Advanced Bayesian Multilevel Modeling with the R Package brms.” *The R Journal*, 10(1), 395–411. [DOI: 10.32614/RJ-2018-017](https://doi.org/10.32614/RJ-2018-017) · [Open article](https://journal.r-project.org/articles/RJ-2018-017/). Extends the applied examples to distributional, nonlinear and multivariate multilevel models.
37. **Vehtari, A. et al. (2021).** “Rank-Normalization, Folding, and Localization: An Improved R-hat for Assessing Convergence of MCMC.” *Bayesian Analysis*, 16(2), 667–718. [DOI: 10.1214/20-BA1221](https://doi.org/10.1214/20-BA1221). A key reference for MCMC convergence diagnostics; diagnostics do not prove that a model is appropriate or scientifically valid.
38. **Allen, M. et al. (2019; version 2, 2021).** “Raincloud plots: a multi-platform tool for robust data visualization.” *Wellcome Open Research*, 4, 63. [Version 2 DOI: 10.12688/wellcomeopenres.15191.2](https://doi.org/10.12688/wellcomeopenres.15191.2) · [Open article](https://wellcomeopenresearch.org/articles/4-63/v2). A practical distribution-plus-observation graphic reference with R, Python and MATLAB examples; do not treat a plot style as a substitute for selecting the correct experimental unit.
39. **Crameri, F., Shephard, G.E. & Heron, P.J. (2020).** “The misuse of colour in science communication.” *Nature Communications*, 11, 5444. [DOI: 10.1038/s41467-020-19160-7](https://doi.org/10.1038/s41467-020-19160-7) · [PMC full text](https://pmc.ncbi.nlm.nih.gov/articles/PMC7595127/). Relevant to perceptually informed, accessible colour maps; evaluate palettes for the intended data and accessibility needs.
40. **Eisner, D.A. (2021).** “Pseudoreplication in physiology: More means less.” *The Journal of General Physiology*, 153(2), e202012826. [DOI: 10.1085/jgp.202012826](https://doi.org/10.1085/jgp.202012826) · [PMC full text](https://pmc.ncbi.nlm.nih.gov/articles/PMC7814346/). Simulation-based demonstration of pseudoreplication and nested analysis; physiology is the motivating setting, while the unit-of-analysis lesson is broader.
41. **Ho, J. et al. (2019).** “Moving beyond P values: data analysis with estimation graphics.” *Nature Methods*, 16, 565–566. [DOI: 10.1038/s41592-019-0470-3](https://doi.org/10.1038/s41592-019-0470-3). Publisher full text was not verified as open during this pass; an author preprint is at [bioRxiv DOI 10.1101/377978](https://doi.org/10.1101/377978) (corrected 2026-11-15; the previously recorded 10.1101/574210 is an unrelated paper). Consult the preprint as that version, not as the publisher version. Supports estimation-focused graph workflows.
42. **Makin, T.R. & Orban de Xivry, J.-J. (2019).** “Ten common statistical mistakes to watch out for when writing or reviewing a manuscript.” *eLife*, 8, e48175. [DOI: 10.7554/eLife.48175](https://doi.org/10.7554/eLife.48175) · [PMC full text](https://pmc.ncbi.nlm.nih.gov/articles/PMC6785265/). Broad review/checklist for analysis and interpretation pitfalls; use it to shape warnings and review prompts, not as an executable specification.

Access, license, and review status for these additions are tracked separately in [`PAPERS_FOR_USER_ACCESS_CHECK.md`](PAPERS_FOR_USER_ACCESS_CHECK.md) and [`open_access_sources.json`](open_access_sources.json). A link to an OA article does not mean its text, figures, or code may be copied into the product; verify the specific license before reuse.

### F. Standards and non-paper primary specifications

These are standards/specifications, not peer-reviewed papers:

- [W3C PROV-O](https://www.w3.org/TR/prov-o/) — general provenance vocabulary; map project entities/activities/agents where useful rather than adopting every term uncritically.
- [DataCite Metadata Schema](https://schema.datacite.org/) — research object citation/discovery metadata.
- [Apache Arrow](https://arrow.apache.org/docs/) and [Parquet format](https://parquet.apache.org/docs/) — implementation specifications for in-memory interchange and persistent columnar storage. Evaluate precise interoperability, typing, metadata and version support.
- [UCUM](https://ucum.org/) — machine-readable unit codes; the PRD explicitly marks unit support as an evaluation requirement.
- [SQLite documentation](https://www.sqlite.org/docs.html), especially [transactions](https://www.sqlite.org/lang_transaction.html), [foreign keys](https://www.sqlite.org/foreignkeys.html), and [WAL](https://www.sqlite.org/wal.html) — operational semantics that affect project integrity and recovery.
- [R `stats` documentation](https://stat.ethz.ch/R-manual/R-devel/library/stats/html/00Index.html) — method-specific semantics for `aov` and `TukeyHSD`; record the exact R version and arguments.
- [ARRIVE 2.0](https://arriveguidelines.org/) and [STROBE](https://www.strobe-statement.org/) — examples of domain/study-type reporting guidelines. They should be selected by study context, not applied as universal requirements.

## 5. Free access, search and data-retrieval websites

| Resource | Best use | Access caveat |
|---|---|---|
| [PubMed](https://pubmed.ncbi.nlm.nih.gov/) / [NCBI E-utilities](https://www.ncbi.nlm.nih.gov/books/NBK25501/) | Biomedical and life-science indexing; PMID search and metadata | PubMed is not a universal science index; an indexed abstract does not mean free full text. Prefer PMC where available. |
| [PubMed Central (PMC)](https://pmc.ncbi.nlm.nih.gov/) | Free full-text biomedical articles | Verify the article's license before reusing text, figures or supplement contents. |
| [Europe PMC](https://europepmc.org/) | Biomedical search, grants, preprints and links to full text | Coverage and license differ by record/version. |
| [Google Scholar](https://scholar.google.com/) | Broad citation discovery and cited-by exploration | Access was verification-blocked in this automated run; use manually. Scholar may expose versions/duplicates and does not establish peer-review status or reuse permission. |
| [Google Search](https://www.google.com/) | Publisher pages, repositories, documentation and general discovery | Automated request yielded no result page in this run. Search snippets are not evidence; open and verify the source. |
| [Crossref](https://search.crossref.org/) | DOI metadata and publisher record discovery | Metadata quality varies; Crossref is not a full-text archive. Some API requests in this run were rate-limited. |
| [OpenAlex](https://openalex.org/) | Open scholarly metadata, affiliations, citations and OA locations | Discovery metadata may be incomplete or misclassified; confirm at the publisher/repository. |
| [DOAJ](https://doaj.org/) | Directory of open-access journals | Journal inclusion does not guarantee every article/data asset is reusable; check article license. |
| [Unpaywall](https://unpaywall.org/) | Find legal open-access manuscript locations via DOI | Respect the stated manuscript version and license; do not bypass paywalls. |
| [CORE](https://core.ac.uk/) / [OpenAIRE](https://explore.openaire.eu/) | Institutional/repository copies and research outputs | Confirm the repository's version, authorship, license and whether it is peer reviewed. |
| [Zenodo](https://zenodo.org/), [Dryad](https://datadryad.org/), [Harvard Dataverse](https://dataverse.harvard.edu/), [OSF](https://osf.io/) | Open research data, software releases, supplementary objects | Download only records with clear terms; preserve DOI, version, license and checksum. |
| [NIST StRD](https://www.itl.nist.gov/div898/strd/) | Reference values for nonlinear regression and numerical test suites | It covers a specific family of models, not the whole product's statistical catalogue. |

Legal acquisition rule: use open-access copies exposed by the publisher, PMC, institutional repositories or trusted repositories; do not download or redistribute copyrighted content without permission. Store DOI/PMID and access links in the research register instead of copying article PDFs into the source repository.

## 6. Tools and validation pipeline recommended by phase

The tool list follows the PRDs; it is not permission to add every dependency now.

### P0–P1: project foundation

- Python packaging/environment: `uv` and a generated lockfile; record exact Python, OS and dependency versions.
- Desktop: PySide6/Qt Widgets prototype, with PySide6 imports restricted to presentation.
- Project metadata: SQLite standard library, numbered SQL migrations, foreign keys enabled and checked at connection time.
- Project files: `pathlib`, relative managed paths, SHA-256 for managed inputs/outputs, JSON for compact manifests/configurations.
- Tests and checks: pytest, Ruff; use deterministic temporary projects and migration/foreign-key/reopen tests.
- Safety: no auto-install of R packages at app launch; explicit setup, validated paths, bounded process and archive operations.

### P2–P3: import and design validation

- Import CSV/TSV/XLSX with preview and explicit parser settings; do not silently infer scientific meaning from storage types.
- Store source files intact and hashed. Persist derived tabular representation to Parquet only after validating rows, columns, types, and metadata.
- Model sample/subject/experimental, sampling, assignment and observational units separately; relationships can be optional and domain-dependent.
- Fixture pipeline: valid canonical case → invalid/edge variants → structured validation result → repeatable automated test.
- Avoid implicit row deletion, value coercion, unit conversion, averaging technical replicates, or treating measurements as independent.

### P4: analysis

- Request/response schema validation in Python; separate `Rscript` process with fixed script, argument list, controlled working directory, timeout and structured stderr/logs.
- Run the real R `stats::aov` and `stats::TukeyHSD` fixture calculation, validate structure and values, persist request/configuration/runtime/result and diagnostics separately.
- Compare selected methods against independently computed results or published reference outputs only when definitions, defaults, contrast ordering and missing-data rules match.
- Tests: successful numerical fixture plus malformed request/response, missing R/runtime/package, non-zero exit, timeout/cancel and missing result file. Keep execution success separate from scientific review.

### P5: graph and figure

- Prototype renderer: Matplotlib (as specified); keep graph mapping/configuration separate from renderer.
- Plot raw observations alongside summaries when appropriate; encode independent units/replicate levels explicitly.
- Persist annotation links to analysis/result IDs and revisions; do not rerun tests during render.
- Save figure geometry in normalized/document coordinates, not screen pixels. Test source links, reopen, PDF/PNG output and output metadata.
- Later comparison: Matplotlib vs PyQtGraph for interaction/performance; benchmark identical tasks before switching.

### P6: archive and recovery

- Coordinated SQLite backup/checkpoint + manifest/hash generation; ZIP import rejects traversal and unsafe symlinks.
- Failure-injection tests: interruption, missing/corrupt assets, changed checksums, unsupported schema, permission and disk errors.
- Reopen the extracted archive and check actual relationships/checksums; archive creation success alone is not integrity proof.

### P7–P8: architecture comparison and decision

- Tauri 2 + React/TypeScript only after the same application core is reusable; use a narrow sidecar JSONL contract (or justified secure IPC), never broad arbitrary shell/filesystem commands.
- Same fixtures, analysis implementation, graph config, required workflow, test suite and machine for Qt and Tauri. Report untested features rather than scoring them as equivalent.
- Capture startup, peak memory, grid responsiveness, graph/figure operations, packaging complexity/size, licensing and cross-platform tests.
- Leave production shell undecided until an evidence review and approved ADR.

## 7. Public repositories to study

The general repository snapshot was checked 2026-11-13; a graphics-development supplement was checked 2026-11-15 and is listed below. “Active” means GitHub API reported a recent push and the project was not archived at the time checked; it does not mean every branch/release is production-ready. Use these as architectural and testing references, not as implementation dependencies without a separate license/security/compatibility review.

| Priority | Repository | Why it is relevant | Activity / license evidence from public repository metadata |
|---|---|---|---|
| A | [jasp-stats/jasp-desktop](https://github.com/jasp-stats/jasp-desktop) | GUI-first analysis output, modules, analysis-to-results workflow; direct comparator with peer-reviewed software paper (Love et al. 2019). Study UX, method documentation and test organization; do not assume its architecture maps to PySide. | Not archived; pushed 2026-11-10; public API reported ~1,020 stars. Review its current license and dependencies before reuse. |
| A | [jamovi/jamovi](https://github.com/jamovi/jamovi) | Researcher-facing statistical desktop workflow, spreadsheet, R-backed analysis/modules. Study workflow discoverability and module integration. | Not archived; pushed 2026-11-12; public API reported ~802 stars; API license field was `NOASSERTION`, so inspect actual license files before reuse. |
| A | [scipy/scipy](https://github.com/scipy/scipy) | Established numerical library, strong test and reference conventions. | Not archived; pushed 2026-11-13; BSD 3-Clause reported. |
| A | [pandas-dev/pandas](https://github.com/pandas-dev/pandas) | Tabular data semantics, import edge cases and established testing patterns. | Not archived; pushed 2026-11-12; BSD 3-Clause reported. |
| A | [matplotlib/matplotlib](https://github.com/matplotlib/matplotlib) | PRD renderer candidate; backend/export architecture and rendering tests. | Not archived; pushed 2026-11-12; public API did not reliably expose the license in the retrieved excerpt; inspect `LICENSE` and notices. |
| A | [apache/arrow](https://github.com/apache/arrow) | Authoritative ecosystem project for Arrow/Parquet, interop and format implementation. | Not archived; pushed 2026-11-13; Apache-2.0 reported. |
| A | [tidyverse/ggplot2](https://github.com/tidyverse/ggplot2) | Grammar-of-Graphics model, reproducible plot specification, layering and scales. | Not archived; pushed 2026-11-11; API metadata did not establish a clear SPDX license in the retrieved excerpt; verify package/repository license. |
| B | [mwaskom/seaborn](https://github.com/mwaskom/seaborn) | Statistical visualization conventions, distributions and sensible plotting API design. | Not archived; BSD 3-Clause reported; pushed 2026-10-08. |
| B | [pyqtgraph/pyqtgraph](https://github.com/pyqtgraph/pyqtgraph) | Qt-native interactive plotting and performance comparison candidate. | Not archived; pushed 2026-11-09; GitHub API classified license as `NOASSERTION`/other; review before reuse. |
| B | [datalad/datalad](https://github.com/datalad/datalad) | Provenance, data/code relationships and reproducible dataset management; linked to JOSS paper by Halchenko et al. | Not archived; pushed 2026-11-12; API license metadata was `NOASSERTION`; verify before reuse. |
| B | [psychopy/psychopy](https://github.com/psychopy/psychopy) | Long-lived scientific desktop software, cross-platform packaging and published software paper. | Not archived; pushed 2026-11-13; GPL-3.0 reported; domain-specific and copyleft obligations require review. |

### Graphics-development coverage (supplement checked 2026-11-15)

The current PRDs select Matplotlib for static graphs, consider Plotly for interactive graphs, and leave the figure editor as a Qt Graphics View/web-canvas comparison. The following additions broaden the references across those seams; they are study candidates, not a renderer or dependency decision.

| Area | Repository and citation route | What to study | Limits / questions to test |
|---|---|---|---|
| Declarative chart specification | [vega/vega-lite](https://github.com/vega/vega-lite); Satyanarayan et al. (2017), *Vega-Lite: A Grammar of Interactive Graphics*, IEEE TVCG 23(1):341–350, [DOI](https://doi.org/10.1109/TVCG.2016.2599030). | Serializable chart specs, encodings, facets, layers and composition. | A renderer grammar is not PyR's scientific graph model; annotations must link to saved analysis-result revisions. |
| Python authoring API | [vega/altair](https://github.com/vega/altair); VanderPlas et al. (2018), *Altair: Interactive Statistical Visualizations for Python*, JOSS 3(32):1057, [DOI](https://doi.org/10.21105/joss.01057). | Mapping from typed Python objects to a declarative, serializable Vega-Lite specification. | Python authoring and browser rendering do not supply a GUI-first figure editor. |
| Visualization runtime | [vega/vega](https://github.com/vega/vega). | Runtime evaluation, interaction, layout and separation of specification from rendering. | Browser-oriented; no scientific-method validation or native Qt integration is implied. Cite a release/commit when discussing implementation details. |
| Static specification export | [vega/vl-convert](https://github.com/vega/vl-convert). | Headless conversion of Vega/Vega-Lite/SVG to SVG, PNG, JPEG and PDF; compare reproducibility and vector output. | The checked README did not list TIFF. Validate exact dimensions, fonts, clipping and rasterized content; this is not a drop-in replacement for the PRD renderer. |
| Interactive visualization | [plotly/plotly.py](https://github.com/plotly/plotly.py); the repository's [CITATION.cff](https://github.com/plotly/plotly.py/blob/main/CITATION.cff) specifies a versioned Zenodo DOI. | Interactive graph objects, specification persistence and static-export boundary. | Verify static-export dependencies and output fidelity for each chosen version; interaction alone does not satisfy publication export requirements. |
| Browser visualization | [bokeh/bokeh](https://github.com/bokeh/bokeh). | Browser interactions and the client/server boundary for linked views. | Browser-focused, not a native desktop figure composer; cite a specific release/commit because no root CITATION.cff was found on the checked default branch. |
| Multi-panel composition | [thomasp85/patchwork](https://github.com/thomasp85/patchwork). | Plot alignment, nested panel layouts, shared guides and annotations; useful as a composition reference alongside ggplot2. | R/ggplot-specific API, not a GUI editor or renderer-independent figure model. The checked package DESCRIPTION says MIT + file LICENSE. |
| Desktop canvas | [qt/qtbase](https://github.com/qt/qtbase). | Qt Widgets/Graphics View feasibility: scene/item selection, transforms, zoom, resize and interaction. | A low-level canvas is not a scientific figure data model. Test SVG/PDF export and high-DPI behavior separately; Qt/PySide6 licensing depends on version and distribution model. |

#### Graphics-development findings and citation practice

- Keep the graph's data mappings, renderer specification, and composed figure layout as distinct persisted objects. A Vega-Lite/Plotly/Bokeh specification may inform the renderer adapter, but should not replace the project graph contract or source-lineage relationships.
- Treat figure composition as a separate layer: preserve reusable graph references while arranging panels, titles, labels, legends, images and shapes. `patchwork` is a useful implementation reference, not evidence that an R-specific model fits the GUI.
- Build an export comparison fixture for SVG, PDF, PNG and TIFF that checks physical dimensions, clipping, fonts, transparency, vector/raster content and geometry across operating systems. None of the repository inspections here establish that those acceptance tests pass.
- Cite the relevant software paper when it describes the project (Vega-Lite, Altair); use the versioned citation in Plotly's `CITATION.cff`; otherwise cite an exact release/tag or commit plus access date. A GitHub landing-page URL alone does not identify which software version was studied. Citations are not permission to reuse code, documentation or assets.
- `Inkscape` is a possible external vector-editing comparison, but its GitHub page identifies GitLab as the code repository; it is not included as a GitHub code reference here.

### How to inspect these repositories productively

1. Read each upstream `README`, `CITATION.cff`/citation file, `LICENSE`, release notes and contribution/testing docs.
2. Locate project/data models, analysis request/result contracts, provenance, migration and export flows before reading UI details.
3. Check current release cadence, supported Python/R/Qt versions, platform CI, open security advisories and unresolved issues.
4. Extract concepts and test cases; do not copy source code, assets, docs, or code under incompatible licenses.
5. For JASP/jamovi, perform a product usability walkthrough as a separate task; repository metadata cannot prove UX quality.

## 8. Proposed end-to-end research-to-validation pipeline

```text
PRD requirement / user need
  -> research question and evidence record
  -> source + citation + access/license/version
  -> domain rule or software requirement
  -> typed contract + state transition + failure modes
  -> deterministic fixture and independently sourced expected result
  -> unit/integration/system test
  -> platform/runtime record + logs + checksums
  -> scientific review distinct from execution status
  -> traceable project object and release note
```

For statistical features, every pipeline run must also include: validated input dataset version; explicit experimental-unit structure; model/settings/missingness policy; method and runtime versions; diagnostics and warnings; reference tolerance; and a qualified reviewer. For plots, validate input mapping and saved configuration separately from statistical result generation.

Suggested evidence register fields: `evidence_id`, requirement IDs, question, citation/URL, DOI/PMID/version, peer-review status, access/license, last verified date, extracted finding (paraphrased), applicability, limitations, confidence, reviewer, related tests/ADR. Keep source text excerpts short and only when permitted.

## 9. Next work, blockers, and recommended sequence

1. **Owner review of audit/readiness decisions:** resolve the P0 questions listed in [PRD conflicts and open decisions](../audit/PRD_CONFLICTS_AND_OPEN_DECISIONS.md), notably Python/R baseline, Git initialization/remote, macOS-only exit-gate exception, project license status, and duplicate `prompt/` disposition. The audit reports no technical blocker, but those approvals are open.
2. **Approve P0 only:** initialize repository foundation, run a real dependency resolution/lock, smoke-test the GUI and report platform coverage. Do not start P1 or install dependencies until P0 is authorized.
3. **P1–P3:** complete project integrity, source preservation/import, and explicit unit/design mapping before implementing statistical features.
4. **P4:** obtain a statistician review of the one-way ANOVA/Tukey workflow and diagnostics contract. Keep diagnostics informative, not simplistic pass/fail validity claims.
5. **P5–P6:** validate visual conventions and file/archive integrity, including failure recovery.
6. **P7–P8:** run a fair shell comparison only after shared core and the Qt vertical slice exist; approve the architecture ADR before MVP work.
7. **Before broad MVP methods:** commission method-by-method literature reviews and adversarial fixtures; do not mark a statistical method Verified based on UI completion or agreement with one engine alone.

### Important open specifications to resolve before the corresponding milestone

- The audit flags v1.0 vs v1.1 export-format, Tauri-scope, layout, report, and schema differences; preserve the recommended ADR decisions rather than silently choosing.
- P2 needs an explicit record for preserved source-file checksum and interrupted-import recovery.
- P3 needs an explicit dataset-to-design mapping; row count must not be equated to independent `n`.
- P4 has R contract inconsistencies around diagnostics shape, group summaries, alpha/reference-level usage, contrast naming, runtime and scientific review status.
- P5 needs enforced graph-to-figure lineage and a decision on mandatory TIFF vs PNG export.
- Do not add all papers, libraries, methods, or specialist datasets into the product itself; document and validate one workflow at a time.

## 10. Further search queries for a scoped systematic review

Use each database's syntax and record the search date, exact query, filters and screening decision. Search multiple disciplines because biomedical indexing alone will bias the evidence.

- `"experimental unit" AND pseudoreplication AND software`
- `pseudoreplication OR subsampling OR nested data AND design AND statistical analysis`
- `"technical replicates" independent experimental unit statistical analysis`
- `missing data censored observations scientific data management software`
- `graphical perception scientific figures raw data visualization research`
- `statistical graphics bar plot individual observations error bars review`
- `statistical analysis software graphical user interface researchers open source validation`
- `research data provenance workflow reproducibility desktop software`
- `scientific data model metadata interoperability experiment sample observation units`
- `GUI statistical software validation reproducibility cross-platform desktop`

Search both canonical articles and citing/cited-by chains. Include method papers, reporting guidelines, software papers and standards as separate evidence classes. Screen against: relevance to general scientific workflows; peer-review status; full-text/legal access; method/claim scope; correction/retraction status; software/data version; and conflicts/limitations.

