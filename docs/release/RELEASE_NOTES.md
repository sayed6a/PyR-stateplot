# PyR stateplot 0.1.0: release notes (draft)

**Not released.** This draft describes the state of 2026-12-20. The version number, the date and the download address are added when the release candidate exists.

PyR stateplot takes you from a data file to a checked analysis, a figure and a report, without writing code. Every result stays linked to the data and settings it came from.

## What it does

- **Data:** import CSV, other text files and Excel. The original file is kept unchanged, and every change makes a new version.
- **Experimental design:** independent groups, pairs, two crossed factors, or measured variables. The program counts independent units, not rows.
- **Analyses in R:** descriptive statistics; t-tests, Mann–Whitney and Wilcoxon; one-way ANOVA with Games–Howell, Tukey HSD or Dunnett; two-way ANOVA; Kruskal–Wallis with Dunn's comparisons; correlation; linear regression. A guide suggests a method from your design and not from your results.
- **Graphs:** nine types, as PDF, SVG, PNG or TIFF. Values on a graph come from the stored result.
- **Figures:** several panels on a page with its real size.
- **Reports:** PDF with methods, results, tables, figures and a record of versions.
- **Archives:** the whole project in one checked ZIP file.

The user guide is in the program under **Help › User Guide**.

## What you need

- macOS on Apple silicon. Tested on macOS 26.6 only.
- R 4.5 or later with the package jsonlite, and mvtnorm for Dunnett's comparisons. R is not included.
- About 250 MB of disk space.

Windows is planned for this release but has not been tested.

## Please know before you use it

- **The statistical methods have not had an independent scientific review.** They agree with independent implementations, and with published or certified values where these were available. `docs/research/real_data_validation/REPORT.md` lists each comparison and each gap.
- The program is not yet signed by a registered developer, so macOS warns when it is opened.
- Not included: mixed models, repeated measures beyond pairs, tests for counts or categories, survival analysis, reports in Word format, translations.
- It was not tested with a screen reader.
- Archives are not encrypted.

## Licence

Free software under the GNU General Public License, version 3 or later, without any warranty. The licences of its parts are in the program under **Help › Third-party Notices**.
