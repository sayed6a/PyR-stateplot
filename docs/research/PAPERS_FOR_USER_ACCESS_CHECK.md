# PyR stateplot — Papers for full-text access check

**Prepared:** 2026-11-13  
**Purpose:** List references from the research brief for which I did not retrieve a complete article text or verify a legal full-text copy.

## Important distinction

I did **not** download/read any complete paper PDF in the previous research pass. Since then the user has supplied eight PDFs, listed in the update section below; everything else on this page is unchanged. Some entries in the main research brief have known open-full-text links, but those texts were not read. This list prioritizes references for which the brief has only a DOI/publisher or index link and no verified full-text copy.

An automated fetch failure does **not** establish that the paper is paywalled or that access was denied to you. It may be a publisher's bot restriction, a browser/network issue, or a subscription requirement. Use your institution/library access or a legal author/institutional repository copy. Do not redistribute a paper unless its license permits it.

## Update 2026-11-13: user-supplied full text

The user downloaded nine of the papers below through their own access. They were read locally and are now recorded in [`open_access_sources.json`](open_access_sources.json) under `user_supplied_full_text`, with the checksum of each file, review coverage, licence note and milestone relevance. The PDFs stay outside the repository. Original list numbers are kept so the remaining rows can still be referenced.

| # | Reference | Status |
|---|---|---|
| 2 | Jensen et al. (2018), blocking and experimental design | Full text reviewed. |
| 3 | Wasserstein & Lazar (2016), ASA statement on p-values | Full text reviewed; online supplementary commentaries not reviewed. |
| 4 | Greenland et al. (2016), guide to misinterpretations | Full text reviewed; the article is CC BY 4.0. |
| 11 | Lang & Altman, SAMPL guidelines | Full text reviewed. The file is the 2015 republication in *International Journal of Nursing Studies* 52(1):5–9, [DOI](https://doi.org/10.1016/j.ijnurstu.2014.09.006); the original chapter is in *Science Editors' Handbook* (2013). |
| 12 | Cumming (2014), “The New Statistics: Why and How” | **Partially reviewed** (added later on 2026-11-13). PDF pages 1–10 of 23 and the full table of 25 guidelines were read; pages 11–23 were not. |
| 13 | Cleveland & McGill (1984), graphical perception | **Partially reviewed.** The file is a scanned image; OCR text of sections 1–5.2 (PDF pages 1–18 of 25) was read. Section 5.3 onward and the figures were not reviewed. |
| 17 | “Reproducible Research: Addressing the Need for Data and Code Sharing in Computational Science” (2010) | Full text reviewed. The byline is the Yale Law School Roundtable on Data and Code Sharing (Stodden is in the writing group), and it is a news article with recommendations, not a research study. |
| 18 | Hunter (2007), Matplotlib | Full text reviewed. |
| 19 | Peirce et al. (2019), PsychoPy2 | Full text reviewed; the article is CC BY 4.0. |

The file named `Reproducible_Research.pdf` is entry 17, not entry 16 (Peng 2011, *Science*), which is still outstanding.

## Priority list: full text not verified

| # | Reference | DOI / access starting point | Retrieval note |
|---|---|---|---|
| 1 | Hurlbert, S.H. (1984), “Pseudoreplication and the design of ecological field experiments,” *Ecological Monographs* 54(2), 187–211. | [DOI](https://doi.org/10.2307/1942661) | Full text not retrieved; publisher/repository availability not checked. |
| 5 | Amrhein, V., Greenland, S. & McShane, B. (2019), “Scientists rise up against statistical significance,” *Nature* 567, 305–307. | [DOI](https://doi.org/10.1038/d41586-019-00857-9) | Automated Nature fetch returned HTTP 406; this is not proof of subscription denial. |
| 6 | Gelman, A. & Stern, H. (2006), “The Difference Between ‘Significant’ and ‘Not Significant’ is not Itself Statistically Significant,” *The American Statistician* 60(4), 328–331. | [DOI](https://doi.org/10.1198/000313006X152649) | Full text not retrieved; publisher/repository availability not checked. |
| 7 | Benjamini, Y. & Hochberg, Y. (1995), “Controlling the False Discovery Rate: A Practical and Powerful Approach to Multiple Testing,” *JRSS Series B* 57(1), 289–300. | [DOI](https://doi.org/10.1111/j.2517-6161.1995.tb02031.x) | Full text not retrieved; publisher/repository availability not checked. |
| 8 | Welch, B.L. (1951), “On the comparison of several mean values: an alternative approach,” *Biometrika* 38(3–4), 330–336. | [DOI](https://doi.org/10.1093/biomet/38.3-4.330) | Automated Oxford Academic fetch returned HTTP 403; not proof of subscription denial. |
| 9 | Tukey, J.W. (1949), “Comparing individual means in the analysis of variance,” *Biometrics* 5(2), 99–114. | [DOI](https://doi.org/10.2307/3001913) | JSTOR page did not load completely in the automated fetch; check institutional access or a legal repository copy. |
| 10 | Shapiro, S.S. & Wilk, M.B. (1965), “An analysis of variance test for normality (complete samples),” *Biometrika* 52(3–4), 591–611. | [DOI](https://doi.org/10.1093/biomet/52.3-4.591) | Automated Oxford Academic fetch returned HTTP 403; not proof of subscription denial. |
| 14 | Lane, D.M. et al. (2009), “Designing Better Graphs by Including Distributional Information and Integrating Words, Numbers, and Images,” *Psychological Methods* 14(3), 239–257. | [DOI](https://doi.org/10.1037/a0016620) | Full text not retrieved; publisher/repository availability not checked. |
| 15 | Drummond, G.B. & Vowler, S.L. (2011), “Show the data, don’t conceal them,” *Journal of Physiology* 589(8), 1861–1863. | [DOI](https://doi.org/10.1113/jphysiol.2011.205062) | DOI verified against Crossref metadata on 2026-11-14; full text not retrieved. |
| 16 | Peng, R.D. (2011), “Reproducible Research in Computational Science,” *Science* 334(6060), 1226–1227. | [DOI](https://doi.org/10.1126/science.1213847) | Full text not retrieved; publisher/repository availability not checked. |

## Papers with legal full-text links identified, but not read/downloaded

These were listed with an open full-text endpoint in the main research brief. The endpoint was identified, but I did not retrieve or review the full article:

- Lazic (2010), [PMC](https://pmc.ncbi.nlm.nih.gov/articles/PMC2817684/)
- Lord et al. (2020), [PMC](https://pmc.ncbi.nlm.nih.gov/articles/PMC7265319/)
- McKinnon Reish et al. (2024), [PubMed record](https://pubmed.ncbi.nlm.nih.gov/39082810/) (PubMed marked it as a free PMC article; open the PMC link from the record)
- Weissgerber et al. (2015), [PLOS full text](https://journals.plos.org/plosbiology/article?id=10.1371/journal.pbio.1002128)
- Rougier et al. (2014), [PLOS full text](https://journals.plos.org/ploscompbiol/article?id=10.1371/journal.pcbi.1003833)
- Wickham (2014), [Journal of Statistical Software](https://www.jstatsoft.org/article/view/v059i10)
- Sandve et al. (2013), [PLOS full text](https://journals.plos.org/ploscompbiol/article?id=10.1371/journal.pcbi.1003285)
- Wilson et al. (2017), [PLOS full text](https://journals.plos.org/ploscompbiol/article?id=10.1371/journal.pcbi.1005510)
- Wilkinson et al. (2016), [Scientific Data full text](https://www.nature.com/articles/sdata201618)
- Halchenko et al. (2021), [JOSS article](https://joss.theoj.org/papers/10.21105/joss.03262)
- Virtanen et al. (2020), [Nature Methods full text](https://www.nature.com/articles/s41592-019-0686-2)
- Waskom (2021), [JOSS article](https://joss.theoj.org/papers/10.21105/joss.03021)
- Love et al. (2019), [Journal of Statistical Software article](https://www.jstatsoft.org/article/view/v088i02)

## Legal ways to look for copies

1. Open the DOI, then use the publisher’s access options.
2. Search the exact title in [Google Scholar](https://scholar.google.com/) and use “all versions” to check author or institutional repository copies. Scholar access was verification-blocked in the previous automated search, so use a normal browser.
3. Check [Unpaywall](https://unpaywall.org/) or [OpenAlex](https://openalex.org/) for a legal repository location.
4. Search the author’s institutional repository or contact the corresponding author/library.
5. For biomedical work, check the linked [PubMed Central](https://pmc.ncbi.nlm.nih.gov/) record.

The previous Crossref HTTP 429 responses were rate limits on metadata queries, not evidence that any article itself was inaccessible.

## Added 2026-11-13: gap-filling papers that need your access

These were identified to cover areas the evidence base lacks. For each one the DOI was checked in Crossref and matches the title, authors and journal shown, except where noted. No open licence was found, so none was retrieved or read. Six further gap-filling papers are open access and are listed in [`open_access_sources.json`](open_access_sources.json) under `gap_candidates_open_access`.

| ID | Reference | DOI | Gap it fills |
|---|---|---|---|
| G1 | Dunnett CW (1955), “A Multiple Comparison Procedure for Comparing Several Treatments with a Control,” *JASA* 50(272):1096–1121. | [DOI](https://doi.org/10.1080/01621459.1955.10501294) | post-hoc comparison against a control (MVP) |
| G2 | Holm S (1979), “A simple sequentially rejective multiple test procedure,” *Scandinavian Journal of Statistics* 6(2):65–70. | none found | multiplicity adjustment. No DOI found in Crossref; the citation is from memory and unverified. Look it up on JSTOR. |
| G3 | Brown MB, Forsythe AB (1974), “Robust Tests for the Equality of Variances,” *JASA* 69(346):364–367. | [DOI](https://doi.org/10.1080/01621459.1974.10482955) | variance-homogeneity diagnostic |
| G4 | Welch BL (1947), “The generalization of ‘Student's’ problem when several different population variances are involved,” *Biometrika* 34(1–2):28–35. | [DOI](https://doi.org/10.1093/biomet/34.1-2.28) | Welch's t-test (MVP) |
| G5 | Kruskal WH, Wallis WA (1952), “Use of Ranks in One-Criterion Variance Analysis,” *JASA* 47(260):583–621. | [DOI](https://doi.org/10.1080/01621459.1952.10483441) | rank-based alternative to one-way ANOVA |
| G6 | Mann HB, Whitney DR (1947), “On a Test of Whether one of Two Random Variables is Stochastically Larger than the Other,” *Annals of Mathematical Statistics* 18(1):50–60. | [DOI](https://doi.org/10.1214/aoms/1177730491) | rank-based two-group test. Hosted on Project Euclid, which may be free to read; licence not checked. |
| G7 | Zimmerman DW (2004), “A note on preliminary tests of equality of variances,” *British Journal of Mathematical and Statistical Psychology* 57(1):173–181. | [DOI](https://doi.org/10.1348/000711004849222) | whether to pre-test assumptions |
| G8 | Rasch D, Kubinger KD, Moder K (2011), “The two-sample t test: pre-testing its assumptions does not pay off,” *Statistical Papers* 52(1):219–231. | [DOI](https://doi.org/10.1007/s00362-009-0224-x) | whether to pre-test assumptions |
| G9 | McCullough BD (1998), “Assessing the Reliability of Statistical Software: Part I,” *The American Statistician* 52(4):358–366. | [DOI](https://doi.org/10.1080/00031305.1998.10480597) | numerical accuracy testing of statistical software (P4) |
| G10 | McCullough BD, Heiser DA (2008), “On the accuracy of statistical procedures in Microsoft Excel 2007,” *Computational Statistics & Data Analysis* 52(10):4570–4578. | [DOI](https://doi.org/10.1016/j.csda.2008.03.004) | numerical accuracy; use of NIST reference datasets |
| G11 | Appelbaum M et al. (2018), “Journal article reporting standards for quantitative research in psychology,” *American Psychologist* 73(1):3–25. | [DOI](https://doi.org/10.1037/amp0000191) | reporting standard. Crossref lists an APA open-access policy link; check whether the article itself is free. |
| G12 | Wasserstein RL, Schirm AL, Lazar NA (2019), “Moving to a World Beyond ‘p < 0.05’,” *The American Statistician* 73(sup1):1–19. | [DOI](https://doi.org/10.1080/00031305.2019.1583913) | follow-up to the ASA statement. Possibly free to read; not confirmed. |
| G13 | Rubin DB (1976), “Inference and missing data,” *Biometrika* 63(3):581–592. | [DOI](https://doi.org/10.1093/biomet/63.3.581) | missing-data model |
| G14 | Leys C et al. (2013), “Detecting outliers: Do not use standard deviation around the mean, use absolute deviation around the median,” *Journal of Experimental Social Psychology* 49(4):764–766. | [DOI](https://doi.org/10.1016/j.jesp.2013.03.013) | outlier flagging |
| G15 | Wickham H (2010), “A Layered Grammar of Graphics,” *Journal of Computational and Graphical Statistics* 19(1):3–28. | [DOI](https://doi.org/10.1198/jcgs.2009.07098) | graph specification model |
| G16 | Wilkinson L (2005), *The Grammar of Graphics*, 2nd ed., Springer (book). | [DOI](https://doi.org/10.1007/0-387-28695-0) | graph specification model; a book, lower priority than Wickham 2010 |
| G17 | Bolker BM et al. (2009), “Generalized linear mixed models: a practical guide for ecology and evolution,” *Trends in Ecology & Evolution* 24(3):127–135. | [DOI](https://doi.org/10.1016/j.tree.2008.10.008) | mixed models from a non-biomedical field |

## Added 2026-11-13: broader statistics and graphics references

These references broaden the research brief beyond the P4 one-way ANOVA. Their bibliographic metadata and access routes were checked, but their full texts have **not** been reviewed for this update. “Link identified” does not mean a local download exists; Downloads were not re-scanned for these titles during this pass.

| Reference | Full-text route and access status |
|---|---|
| Sterne et al. (2009), “Multiple imputation for missing data in epidemiological and clinical research: potential and pitfalls,” *BMJ* 338:b2393. [DOI](https://doi.org/10.1136/bmj.b2393) | [BMJ full text](https://www.bmj.com/content/338/bmj.b2393) and [PMC](https://pmc.ncbi.nlm.nih.gov/articles/PMC2714692/) identified. BMJ labels it open access, CC BY-NC; full text not reviewed. |
| Lakens (2022), “Sample Size Justification,” *Collabra: Psychology* 8(1):33267. [DOI](https://doi.org/10.1525/collabra.33267) | Publisher/OpenAlex record identifies an OA CC BY version; automated publisher retrieval was blocked (403). Full text not retrieved or reviewed. |
| Jolliffe & Cadima (2016), “Principal component analysis: a review and recent developments,” *Philosophical Transactions of the Royal Society A* 374(2065):20150202. [DOI](https://doi.org/10.1098/rsta.2015.0202) | [PMC full text](https://pmc.ncbi.nlm.nih.gov/articles/PMC4792409/) identified and article page retrieved. Reuse license not confirmed; full text not reviewed. |
| Bürkner (2017), “brms: An R Package for Bayesian Multilevel Models Using Stan,” *Journal of Statistical Software* 80(1):1–28. [DOI](https://doi.org/10.18637/jss.v080.i01) | [Journal article page and paper file](https://www.jstatsoft.org/article/view/v080i01) identified. Article text not reviewed; license not confirmed in this pass. |
| Bürkner (2018), “Advanced Bayesian Multilevel Modeling with the R Package brms,” *The R Journal* 10(1):395–411. [DOI](https://doi.org/10.32614/RJ-2018-017) | [Open journal article](https://journal.r-project.org/articles/RJ-2018-017/) retrieved partially by web fetch. Not fully reviewed; license not confirmed. |
| Vehtari et al. (2021), “Rank-Normalization, Folding, and Localization: An Improved R-hat for Assessing Convergence of MCMC,” *Bayesian Analysis* 16(2):667–718. [DOI](https://doi.org/10.1214/20-BA1221) | Project Euclid/OpenAlex identify an OA record; the publisher page blocked automated retrieval. Full text not retrieved or reviewed; verify current license. |
| Allen et al. (2019; version 2, 2021), “Raincloud plots: a multi-platform tool for robust data visualization,” *Wellcome Open Research* 4:63. [Version 2 DOI](https://doi.org/10.12688/wellcomeopenres.15191.2) | [Version 2 full-text page](https://wellcomeopenresearch.org/articles/4-63/v2) identified; Crossref reports CC BY 4.0. Full text not reviewed. |
| Crameri, Shephard & Heron (2020), “The misuse of colour in science communication,” *Nature Communications* 11:5444. [DOI](https://doi.org/10.1038/s41467-020-19160-7) | [PMC full text](https://pmc.ncbi.nlm.nih.gov/articles/PMC7595127/) identified; CC BY 4.0. Already present in the machine-readable gap-candidate list; full text not reviewed. |
| Eisner (2021), “Pseudoreplication in physiology: More means less,” *The Journal of General Physiology* 153(2):e202012826. [DOI](https://doi.org/10.1085/jgp.202012826) | [PMC full text](https://pmc.ncbi.nlm.nih.gov/articles/PMC7814346/) identified and article page retrieved. CC BY-NC-SA; cite ideas but do not reuse text/figures in the product. Full text not reviewed. |
| Ho et al. (2019), “Moving beyond P values: data analysis with estimation graphics,” *Nature Methods* 16:565–566. [DOI](https://doi.org/10.1038/s41592-019-0470-3) | Publisher version not verified as open. An author preprint exists at [bioRxiv DOI 10.1101/377978](https://doi.org/10.1101/377978) (titled “Moving beyond P values: Everyday data analysis with estimation plots”; Crossref links it to the journal article). *Corrected 2026-11-15: the DOI 10.1101/574210 recorded here earlier belongs to an unrelated hamstring-coactivation preprint.* Use/cite the preprint as that version. Not reviewed. |
| Makin & Orban de Xivry (2019), “Ten common statistical mistakes to watch out for when writing or reviewing a manuscript,” *eLife* 8:e48175. [DOI](https://doi.org/10.7554/eLife.48175) | [PMC full text](https://pmc.ncbi.nlm.nih.gov/articles/PMC6785265/) identified; CC BY 4.0. Already present in the machine-readable gap-candidate list; full text not reviewed. |

## Downloads check — files modified today (2026-11-13)

I checked only research-like document filenames in `~/Downloads` whose local modification date is 2026-11-13. I did not inspect unrelated files. The check found:

- Jensen et al. (2018), blocking (#2; previously logged as reviewed).
- Wasserstein & Lazar (2016), ASA p-values (#3; previously logged as reviewed).
- Cleveland & McGill (1984), graphical perception (#13; previously logged as partially reviewed).
- “Reproducible Research” (2010), Yale Roundtable (#17; **not** Peng (2011), #16).
- Hunter (2007), Matplotlib (#18; previously logged as reviewed).
- Cumming (2014), “The New Statistics” (#12; previously logged as partially reviewed).
- Welch (1947), G4; `welch-1947.pdf`.
- Kruskal & Wallis (1952), G5; `Kruskal and Wallis 1952.pdf`.
- Wasserstein et al. (2019), G12, “Moving to a World Beyond ‘p < 0.05’.” This is **not** Amrhein et al. (2019), #5.
- Bolker-named PDFs. The file titled “Ecological Models and Data in R by Bolker” appears to be a book review, not the G17 article. `bolker 2009.pdf` had no indexed title metadata, so it remains unidentified and is not counted as G17.

The following items on the original priority list were **not found among today's matching downloads**:

1. Hurlbert (1984), pseudoreplication.
2. Amrhein, Greenland & McShane (2019), “Scientists rise up against statistical significance.”
3. Gelman & Stern (2006), significance comparison.
4. Benjamini & Hochberg (1995), false discovery rate.
5. Welch (1951), comparison of several means — distinct from the Welch (1947) PDF downloaded today.
6. Tukey (1949), individual means in ANOVA.
7. Shapiro & Wilk (1965), normality test.
8. Lane et al. (2009), distributional information in graph design.
9. Drummond & Vowler (2011), “Show the data, don’t conceal them.”
10. Peng (2011), “Reproducible Research in Computational Science.”

Other gap candidates not found in today's matching downloads: Dunnett (1955), Holm (1979), Brown & Forsythe (1974), Mann & Whitney (1947), Zimmerman (2004), Rasch et al. (2011), McCullough (1998), McCullough & Heiser (2008), Appelbaum et al. (2018), Rubin (1976), Leys et al. (2013), Wickham (2010), Wilkinson (2005), and the specific Bolker et al. (2009) GLMM paper. “Not found today” does not mean absent from Downloads entirely; some candidate filenames (including Brown & Forsythe, Rasch et al., and Appelbaum et al.) were present in the earlier all-download filename scan but were not modified today.

This was a filename/date comparison, not a full-text content audit. Ambiguous files are not treated as matches without title confirmation.

## Status at 2026-11-14

Twenty-five new files were found in Downloads and identified; details and checksums are in [`open_access_sources.json`](open_access_sources.json) under `user_supplied_identified_not_reviewed`. **None of them has been read yet.**

### Received (identified, not yet read)

| List entry | Source | Note |
|---|---|---|
| G4 | Welch 1947 | Scanned; needs OCR. |
| G5 | Kruskal & Wallis 1952 | Scanned, 39 pages; needs OCR. |
| G6 | Mann & Whitney 1947 | Scanned; needs OCR. |
| G8 | Rasch, Kubinger & Moder 2011 | Published PDF plus an author manuscript (.doc). |
| G11 | Appelbaum et al. 2018 (APA reporting standards) | |
| G12 | Wasserstein, Schirm & Lazar 2019 | Two copies. |
| G14 | Leys et al. 2013 | |
| G17 | Bolker et al. 2009 | With supplements mmc1–mmc3. |
| G16 | Wilkinson, *The Grammar of Graphics* | **Front matter only** (15 pages); chapters still missing. |
| book | Bolker, *Ecological Models and Data in R* | 2007 manuscript draft, 516 pages. |
| book | Goh, *Learn R for Applied Statistics* (Apress) | 254 pages. |
| book | Okoye & Hosseini, *R Programming: Statistical Data Analysis in Research* (Springer) | 314 pages; PDF and EPUB. |

### Downloaded but not what the list asked for

| File | What it is | Still missing |
|---|---|---|
| `Robust_tests_for_the_equality_of_variances.pdf` | Stata Technical Bulletin STB-25 (1995), which contains a note with that title | G3 Brown & Forsythe 1974 |
| `2005-014.pdf` | Anderson, Greene, McCullough & Vinod (2005) working paper on data and code archives | G9 McCullough 1998 |
| `Biometrics - 2009 - Fewster - …pdf` | Book-review section containing a review of Bolker's book | — |
| `s41598-024-83273-y.pdf` | Shin & Park 2024, extreme-value model for streamflow | not on any list |
| `psych20120500009_14776982.pdf` | 2012 applied path-analysis study in *Psychology* | not on any list |

### Still missing

From the original list: 1 Hurlbert 1984 · 5 Amrhein et al. 2019 · 6 Gelman & Stern 2006 · 7 Benjamini & Hochberg 1995 · 8 Welch 1951 · 9 Tukey 1949 · 10 Shapiro & Wilk 1965 · 14 Lane et al. 2009 · 15 Drummond & Vowler 2011 · 16 Peng 2011.

From the gap list: G1 Dunnett 1955 · G2 Holm 1979 · G3 Brown & Forsythe 1974 · G7 Zimmerman 2004 · G9 McCullough 1998 · G10 McCullough & Heiser 2008 · G13 Rubin 1976 · G15 Wickham 2010 · G16 Wilkinson 2005 (chapters).

## Status at 2026-11-14 (second check, 09:50–09:56 downloads)

Five more papers received and identified, all with a readable text layer: **Welch 1951** (list 8), **Tukey 1949** (list 9), **Shapiro & Wilk 1965** (list 10), **Dunnett 1955** (G1) and **Brown & Forsythe 1974** (G3). This replaces the "still missing" list in the previous status section.

### Still missing now

From the original list: 1 Hurlbert 1984 · 5 Amrhein et al. 2019 · 6 Gelman & Stern 2006 · 7 Benjamini & Hochberg 1995 · 14 Lane et al. 2009 · 15 Drummond & Vowler 2011 · 16 Peng 2011.

From the gap list: G2 Holm 1979 · G7 Zimmerman 2004 · G9 McCullough 1998 · G10 McCullough & Heiser 2008 · G13 Rubin 1976 · G15 Wickham 2010 · G16 Wilkinson 2005 (chapters; only the front matter was received).

## Added 2026-11-14: correct source for the Tukey HSD test

Tukey 1949 (list entry 9), now read, describes a different multi-step grouping procedure, not the all-pairs studentized-range test ("Tukey HSD") that PRD v1.1 uses in P4. Citing it for Tukey HSD would be a citation error. Sources for the test actually used:

| ID | Reference | DOI | Access |
|---|---|---|---|
| G18 | Kramer CY (1956), "Extension of Multiple Range Tests to Group Means with Unequal Numbers of Replications," *Biometrics* 12(3):307–310. | [DOI](https://doi.org/10.2307/3001469) | Closed (OpenAlex). **Needs your download.** |
| G19 | Hayter AJ (1984), "A Proof of the Conjecture that the Tukey-Kramer Multiple Comparisons Procedure is Conservative," *Annals of Statistics* 12(1):61–75. | [DOI](https://doi.org/10.1214/aos/1176346392) | Free to read on Project Euclid; no reuse licence. I can retrieve it. |
| G20 | Tukey JW (1953), "The problem of multiple comparisons," unpublished memorandum, reprinted in *The Collected Works of John W. Tukey*, Vol. VIII (1994). | none found | Book only; existence of the volume confirmed by published reviews, the memorandum itself not located. Library copy if needed. |

## Latest Downloads check — 2026-11-14 (23:33)

The current `~/Downloads` scan found eight additional research PDFs after the earlier morning status. Seven match sources on this list; the eighth is a related but different Tukey-history paper. Files remain outside the repository. Titles were matched using PDF metadata or DOI metadata; **these files have not yet been reviewed and must not be used as evidence yet**. SHA-256 checksums and filenames are recorded in [`open_access_sources.json`](open_access_sources.json) under `user_supplied_downloads_2026_11_14`.

| Reference | Downloaded file | Status |
|---|---|---|
| Holm (1979), “A simple sequentially rejective multiple test procedure” (G2) | `holms.pdf` | Received; not reviewed. |
| Hayter (1984), Tukey–Kramer conservativeness (G19) | `10.1214:aos:1176346392.pdf` | Received; DOI filename matches; not reviewed. |
| Kramer (1956), unequal-replication multiple-range tests (G18) | `https-:doi.org:10.2307:3001469.pdf` | Received; title metadata matches; not reviewed. |
| Gelman & Stern (2006), significance comparison (#6) | `https-:doi.org:10.1198:000313006X152649.pdf` | Received; title metadata matches; not reviewed. |
| McCullough (1998), statistical software reliability (G9) | `https-::doi.org:10.1080:00031305.1998.10480597.pdf` | Received; DOI filename matches; not reviewed. |
| Hurlbert (1984), pseudoreplication (#1) | `https-:doi.org:10.2307:1942661.pdf` | Received; title metadata matches; not reviewed. |
| Benjamini & Hochberg (1995), false discovery rate (#7) | `Benjamini & Hochberg (1995), false discovery rate.pdf` | Received; title metadata matches; not reviewed. |
| Keselman & Rogan (1977), “The Tukey multiple comparison test: 1953–1976” | `https-::doi.org:10.1037:0033-2909.84.5.1050.pdf` | Related historical paper, not G7 Zimmerman (2004) or the Tukey (1953) source itself; not reviewed. |

### Still needed from the user (no matching file in the current Downloads scan)

These are the remaining listed items for which a user-supplied copy is still needed or the existing copy is incomplete. “Needed” does not necessarily mean paywalled: it means there is no complete matching local file currently recorded.

| Reference | DOI / access starting point | What is still needed |
|---|---|---|
| Amrhein, Greenland & McShane (2019), “Scientists rise up against statistical significance” (#5) | [DOI](https://doi.org/10.1038/d41586-019-00857-9) | Full article. The earlier automated HTTP 406 was not proof of denied access. |
| Lane et al. (2009), distributional information in graph design (#14) | [DOI](https://doi.org/10.1037/a0016620) | Full article. |
| Drummond & Vowler (2011), “Show the data, don’t conceal them” (#15) | [DOI](https://doi.org/10.1113/jphysiol.2011.205062) | Full article. DOI verified against Crossref metadata on 2026-11-14. |
| Peng (2011), “Reproducible Research in Computational Science” (#16) | [DOI](https://doi.org/10.1126/science.1213847) | Full article; the similarly named 2010 Yale Roundtable paper is a different source. |
| McCullough & Heiser (2008), Excel statistical procedures (G10) | [DOI](https://doi.org/10.1016/j.csda.2008.03.004) | Full article; distinct from the McCullough (1998) paper now received. |
| Rubin (1976), “Inference and missing data” (G13) | [DOI](https://doi.org/10.1093/biomet/63.3.581) | Full article. |
| Wickham (2010), “A Layered Grammar of Graphics” (G15) | [DOI](https://doi.org/10.1198/jcgs.2009.07098) | Full article. |
| Zimmerman (2004), preliminary variance tests (G7) | [DOI](https://doi.org/10.1348/000711004849222) | Full article; the similarly named-looking PDF in Downloads is a different 1977 Tukey-history paper. |
| Wilkinson (2005), *The Grammar of Graphics* (G16) | [DOI](https://doi.org/10.1007/0-387-28695-0) | The existing 15-page file is front matter only; the relevant book chapters are still missing. |
| Tukey (1953), “The problem of multiple comparisons” (G20) | No DOI found; reprinted in *The Collected Works of John W. Tukey*, Vol. VIII (1994) | Source text/page range not located; check a library copy if needed. |

### Open full texts Claude can retrieve without a user-supplied copy

The open-access references and their verified source links are catalogued in [`open_access_sources.json`](open_access_sources.json). Earlier scratch copies of those full texts were lost, so Claude should retrieve them again from the listed legal endpoints if needed; they are not part of the user-download-needed list above. A link alone still does not mean the paper has been reviewed.

## Latest Downloads check — 2026-11-14 (23:51)

Nine additional PDFs were found in `~/Downloads` after the 23:33 check. Eight match sources that were still missing at that time; the ninth is a parallel publication of the Drummond & Vowler paper with the same title but a different journal and DOI. The files are still outside the repository and have **not been reviewed**. Checksums and filenames are recorded in [`open_access_sources.json`](open_access_sources.json) under `user_supplied_downloads_2026_11_14`.

| Reference | Downloaded file | Status |
|---|---|---|
| Amrhein, Greenland & McShane (2019), “Scientists rise up against statistical significance” (#5) | `d41586-019-00857-9.pdf` | Received; not reviewed. |
| Lane et al. (2009), distributional information in graph design (#14) | `https-:doi.org:10.1037:a0016620.pdf` | Received; not reviewed. |
| Peng (2011), reproducible research (#16) | `DOI- 10.1126:science.1213847.pdf` | Received; not reviewed. |
| Drummond & Vowler (2011), “Show the data, don’t conceal them” | `10.1152:advan.00009.2011.pdf` | Received parallel publication in *Advances in Physiology Education* 35(2):130–132, DOI [10.1152/advan.00009.2011](https://doi.org/10.1152/advan.00009.2011); not the exact *Journal of Physiology* citation listed above, DOI [10.1113/jphysiol.2011.205062](https://doi.org/10.1113/jphysiol.2011.205062). Not reviewed. |
| McCullough & Heiser (2008), Excel statistical procedures (G10) | `https-::doi.org:10.1016:j.csda.2008.03.004.pdf` | Received; not reviewed. |
| Rubin (1976), missing-data inference (G13) | `https-::doi.org:10.1093:biomet:63.3.581.pdf` | Received; not reviewed. |
| Wickham (2010), “A Layered Grammar of Graphics” (G15) | `https-::doi.org:10.1198:jcgs.2009.07098.pdf` | Received; embedded title metadata matches; not reviewed. |
| Zimmerman (2004), preliminary variance tests (G7) | `https-:doi.org:10.1348:000711004849222.pdf` | Received; embedded title metadata matches; not reviewed. |
| Wilkinson (2005), *The Grammar of Graphics* (G16) | `https-:doi.org:10.1007:0-387-28695-0.pdf` | A 693-page full-length PDF was received, replacing the previously recorded front-matter-only copy; not reviewed. |

### Still missing at 23:51 (superseded by the follow-up below)

At that check, these exact listed source items remained without a matching complete file:

| Reference | DOI / access starting point | Status |
|---|---|---|
| Drummond & Vowler (2011), “Show the data, don’t conceal them” (#15), *Journal of Physiology* 589(8):1861–1863 | [DOI](https://doi.org/10.1113/jphysiol.2011.205062) | Exact cited publication not found. The same-title *Advances in Physiology Education* paper above is a distinct publication; review both before treating it as a substitute. |
| Tukey JW (1953), “The problem of multiple comparisons,” reprinted in *The Collected Works of John W. Tukey*, Vol. VIII (1994) (G20) | No DOI found | The memorandum/book source was not found in Downloads; locate a library copy if it is still needed. |

All other entries in the priority list and G1–G19 gap-filling list have a matching file in Downloads. This does not imply that the separately catalogued open-access full texts are also stored locally. This is a receipt check only; it does not mean the newly received papers have been read or scientifically reviewed.

## Follow-up Downloads check — 2026-11-15 (00:02)

The exact *Journal of Physiology* version of Drummond & Vowler (2011) has now been added:

- DOI: [10.1113/jphysiol.2011.205062](https://doi.org/10.1113/jphysiol.2011.205062)
- File: `https-::doi.org:10.1113:jphysiol.2011.205062.pdf`
- The embedded PDF title matches; the file has 3 pages.
- **Not yet reviewed.** SHA-256: `b98729758707004b1c4a5bc282dc404e08fd5e2952c9447a0fb382da038ada07`.

This resolves the exact Drummond & Vowler item in the priority list. The Tukey (1953) memorandum / *Collected Works* source (G20) remains the only outstanding item in the priority and G1–G20 source lists.

## Remaining-list update — 2026-11-15 (morning)

This consolidates every paper cited in the research files (this list, the build plan, `open_access_sources.json`, `repositories_catalog.json` and `datasets_catalog.json`) against what is reviewed, what is already in `~/Downloads`, and what is reachable without a user copy. Open-access status was checked through OpenAlex; results are recorded under `direct_access_check_2026_11_15` in [`open_access_sources.json`](open_access_sources.json).

### New in Downloads since the 00:02 check

Three Journal of Open Source Software papers (01:35–01:36): *Minion* (optimisation library), *mlrl-testbed* (machine-learning experiments) and *PPanGGOLiN V2* (prokaryotic pangenomes). They are not on any list and fall outside the statistics and graphics scope; they may have been saved as examples of JOSS papers. Recorded with checksums under `user_supplied_downloads_2026_11_15`; not reviewed.

### Still needed from the user

| Reference | DOI | Why |
|---|---|---|
| Tukey JW (1953), “The problem of multiple comparisons,” reprinted in *The Collected Works of John W. Tukey*, Vol. VIII (1994) (G20) | none found | Original source of the Tukey HSD test; book chapter, library copy. Kramer 1956 and Hayter 1984, already in Downloads, cover the unequal-n form. |
| Beall G (1942), “The transformation of data from entomological field experiments…,” *Biometrika* 32(3–4):243–262 | [10.1093/biomet/32.3-4.243](https://doi.org/10.1093/biomet/32.3-4.243) | Closed. Needed only if the `r-insectsprays` dataset candidate is pursued, to document its design and provenance. |

Every other listed paper is either reviewed, already in Downloads, or open (below).

### Papers Claude can access directly

No user download is needed for these. None of them has been reviewed yet unless stated elsewhere; earlier scratch copies were lost, so each must be retrieved again before reading.

**Open licence**

| Paper | DOI | Licence |
|---|---|---|
| Ten simple rules for better figures (Rougier 2014) | [10.1371/journal.pcbi.1003833](https://doi.org/10.1371/journal.pcbi.1003833) | CC0 |
| Tidy data (Wickham 2014) | [10.18637/jss.v059.i10](https://doi.org/10.18637/jss.v059.i10) | CC BY |
| Ten simple rules for reproducible computational research (Sandve 2013) | [10.1371/journal.pcbi.1003285](https://doi.org/10.1371/journal.pcbi.1003285) | CC BY |
| Good enough practices in scientific computing (Wilson 2017) | [10.1371/journal.pcbi.1005510](https://doi.org/10.1371/journal.pcbi.1005510) | CC BY |
| FAIR guiding principles (Wilkinson 2016) | [10.1038/sdata.2016.18](https://doi.org/10.1038/sdata.2016.18) | CC BY |
| DataLad (Halchenko 2021) | [10.21105/joss.03262](https://doi.org/10.21105/joss.03262) | CC BY |
| SciPy 1.0 (Virtanen 2020) | [10.1038/s41592-019-0686-2](https://doi.org/10.1038/s41592-019-0686-2) | CC BY |
| seaborn (Waskom 2021) | [10.21105/joss.03021](https://doi.org/10.21105/joss.03021) | CC BY |
| JASP (Love 2019) | [10.18637/jss.v088.i02](https://doi.org/10.18637/jss.v088.i02) | CC BY |
| Multiple imputation: potential and pitfalls (Sterne 2009) | [10.1136/bmj.b2393](https://doi.org/10.1136/bmj.b2393) | CC BY-NC |
| Sample size justification (Lakens 2022) | [10.1525/collabra.33267](https://doi.org/10.1525/collabra.33267) | CC BY |
| brms (Bürkner 2017) | [10.18637/jss.v080.i01](https://doi.org/10.18637/jss.v080.i01) | CC BY |
| Advanced Bayesian multilevel modelling with brms (Bürkner 2018) | [10.32614/rj-2018-017](https://doi.org/10.32614/rj-2018-017) | CC BY |
| Improved R-hat for MCMC convergence (Vehtari 2021) | [10.1214/20-ba1221](https://doi.org/10.1214/20-ba1221) | CC BY |
| Raincloud plots, version 2 (Allen 2021) | [10.12688/wellcomeopenres.15191.2](https://doi.org/10.12688/wellcomeopenres.15191.2) | CC BY |
| The misuse of colour in science communication (Crameri 2020) | [10.1038/s41467-020-19160-7](https://doi.org/10.1038/s41467-020-19160-7) | CC BY |
| Pseudoreplication in physiology (Eisner 2021) | [10.1085/jgp.202012826](https://doi.org/10.1085/jgp.202012826) | CC BY-NC-SA |
| Packaging research artefacts with RO-Crate (Soiland-Reyes 2022) | [10.3233/ds-210053](https://doi.org/10.3233/ds-210053) | CC BY or CC BY-NC (sources disagree) |
| Altair (VanderPlas 2018) | [10.21105/joss.01057](https://doi.org/10.21105/joss.01057) | CC BY |
| Correction to Delacre et al. 2017 (Welch's t-test) | [10.5334/irsp.661](https://doi.org/10.5334/irsp.661) | CC BY |
| Moving beyond P values, preprint of Ho et al. 2019 | [10.1101/377978](https://doi.org/10.1101/377978) | CC BY-ND (OpenAlex; unconfirmed) |
| Vega-Lite (Satyanarayan 2017); open copy at OSF 10.31219/osf.io/mqzyx | [10.1109/tvcg.2016.2599030](https://doi.org/10.1109/tvcg.2016.2599030) | CC BY on the OSF copy (OpenAlex) |
| Airway RNA-seq source paper (Himes 2014), linked to a dataset candidate | [10.1371/journal.pone.0099625](https://doi.org/10.1371/journal.pone.0099625) | CC BY |
| Bike-sharing source paper (Fanaee-T & Gama 2013), linked to a dataset candidate | [10.1007/s13748-013-0040-3](https://doi.org/10.1007/s13748-013-0040-3) | open on the publisher site; licence not stated |

**Free to read, no open licence recorded (read and paraphrase only)**

| Paper | DOI | Access |
|---|---|---|
| Principal component analysis review (Jolliffe & Cadima 2016) | [10.1098/rsta.2015.0202](https://doi.org/10.1098/rsta.2015.0202) | free on PMC; licence to be checked |
| A host of issues: pseudoreplication in host–microbiota studies (McKinnon Reish 2024) | [10.1128/aem.01033-24](https://doi.org/10.1128/aem.01033-24) | free on PMC; no open licence recorded |
| Wine-quality source paper (Cortez 2009), linked to a dataset candidate | [10.1016/j.dss.2009.05.016](https://doi.org/10.1016/j.dss.2009.05.016) | author repository copy; publisher version closed |

### Correction

The Ho et al. (2019) preprint DOI was recorded as 10.1101/574210, which Crossref identifies as an unrelated paper on hamstring coactivation. The correct preprint is [10.1101/377978](https://doi.org/10.1101/377978). Fixed in this file, the build plan and `open_access_sources.json`.

## Review progress — 2026-11-15

Reviewed from the user's copies, with notes in [`open_access_sources.json`](open_access_sources.json) under `user_supplied_full_text`:

| Reference | Coverage |
|---|---|
| Kramer (1956) (G18) | Full |
| Holm (1979) (G2) | Full; citation confirmed from the paper: *Scand. J. Statist.* 6(2):65–70, JSTOR 4615733, no DOI |
| Benjamini & Hochberg (1995) (#7) | Full |
| Zimmerman (2004) (G7) | Full |
| Hayter (1984) (G19) | Partial, by OCR: introduction, main theorem, extensions; proof only skimmed |

All other files received on 2026-11-14/15 remain unread.

## G20 book located — 2026-11-15

Tukey's 1953 memorandum is reprinted in **Braun HI (ed.) (1994), *The Collected Works of John W. Tukey, Volume VIII: Multiple Comparisons, 1948–1983*, Chapman & Hall/CRC, 560 pp., ISBN 0-412-05121-4 / 978-0-412-05121-0.** The book has no DOI, and no free legal copy was found (no Internet Archive scan, no Google Books record). It needs a library copy or interlibrary loan.

- Open Library: <https://openlibrary.org/books/OL7478173M>
- WorldCat (to find a holding library): <https://search.worldcat.org/search?q=bn:9780412051210> — rate-limited for automated checks, so not verified
- A second Open Library record lists the same title under Van Nostrand Reinhold (1993, ISBN 0-442-01622-0); its relation to the 1994 edition is unverified.
- Published reviews confirming the volume: [JASA 1994](https://doi.org/10.2307/2291036), [Technometrics 1995](https://doi.org/10.2307/1269652), [Biometrics 1995](https://doi.org/10.2307/2533351), [JRSS 1995](https://doi.org/10.2307/2983453).

### Alternatives to the Tukey (1953) memorandum — 2026-11-15

No legal PDF of the *Collected Works* volume was found. These sources cover the same content. Full notes are under `tukey_hsd_source_check.alternatives_2026_11_15` in [`open_access_sources.json`](open_access_sources.json).

| Source | DOI / link | Access |
|---|---|---|
| **Benjamini & Braun (2002), "John W. Tukey's contributions to multiple comparisons," *Annals of Statistics* 30(6):1576–1594** — written by the editor of Vol. VIII | [10.1214/aos/1043351247](https://doi.org/10.1214/aos/1043351247) | Free to read on Project Euclid; my automated download was blocked, so please download it in a browser. Also issued as an ETS report: [10.1002/j.2333-8504.2002.tb01891.x](https://doi.org/10.1002/j.2333-8504.2002.tb01891.x) |
| Keselman & Rogan (1977), "The Tukey multiple comparison test: 1953–1976" | [10.1037/0033-2909.84.5.1050](https://doi.org/10.1037/0033-2909.84.5.1050) | Already in Downloads; not yet read |
| Hsu (1996), *Multiple Comparisons: Theory and Methods* | [10.1201/b15074](https://doi.org/10.1201/b15074) / [10.1007/978-1-4899-7180-7](https://doi.org/10.1007/978-1-4899-7180-7) | Closed; check institutional SpringerLink/CRC access |
| Miller (1981), *Simultaneous Statistical Inference*, 2nd ed. — cited by R's `TukeyHSD` | [10.1007/978-1-4613-8122-8](https://doi.org/10.1007/978-1-4613-8122-8) | Closed; check SpringerLink |
| Hothorn, Bretz & Westfall (2008), simultaneous inference in general parametric models | [10.1002/bimj.200810425](https://doi.org/10.1002/bimj.200810425) | Open repository copy ([10.5282/ubm/epub.2120](https://doi.org/10.5282/ubm/epub.2120)) and CRAN vignette |
| NIST/SEMATECH e-Handbook, §7.4.7.1 "Tukey's method" | <https://www.itl.nist.gov/div898/handbook/prc/section4/prc471.htm> | Free (US government) |

Until the memorandum is read, cite it only as a secondary citation, for example "Tukey (1953; reprinted in Braun 1994), as described in Benjamini & Braun (2002)".

## Downloads check — 2026-11-15 (22:27)

| File | What it is | Status |
|---|---|---|
| `10.1007:978-1-4613-8122-8.pdf` | Miller (1981), *Simultaneous Statistical Inference*, 2nd ed., Springer (310 pp.) | Received; not reviewed |
| `DOI- 10.1214:aos:1043351247.pdf` | Benjamini & Braun (2002), Tukey's contributions to multiple comparisons | Received; not reviewed |
| `10.1093:biomet:32.3-4.243.pdf` | Beall (1942), *Biometrika* 32:243–262 (InsectSprays source) | Received; not reviewed |
| `Tukey (1953), "The problem of multiple comparisons"…pdf` | **Misnamed.** It is Bennett & von Davier (eds.) (2017), *Advancing Human Assessment* (Springer, open access, CC BY-NC 4.0, [10.1007/978-3-319-58689-2](https://doi.org/10.1007/978-3-319-58689-2)), 717 pp. It does **not** contain the memorandum. | One useful fact: the memorandum is pp. 1–300 of *Collected Works* Vol. VIII, in a corrected version prepared by Braun and ETS colleagues |
| `preview-9780429633881_A41880533.pdf` | 42-page publisher preview of the *Handbook of Multiple Comparisons* (CRC) | Not on any list; not reviewed |

G20 (the memorandum itself) therefore remains outstanding; Benjamini & Braun (2002) is the substitute.
