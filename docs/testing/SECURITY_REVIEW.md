# Security review (PRD v1.0 §18)

Reviewed for M9 on 2026-12-19, on macOS arm64. The review was done by the development assistant, by reading the code and by trying hostile input. It is not an independent audit.

## What is protected, and from whom
PyR stateplot runs on the user's own computer with the user's own rights. The realistic risks are a file or project **received from someone else**, and data **leaving the computer** without the user knowing. A person who can already run programs as the user is outside this review.

## Requirements

| PRD v1.0 | Finding | Tests |
|---|---|---|
| §18.1 Offline | No module uses the network. The whole PRD §20 scenario, with R, passes while macOS blocks all network access for it. | `test_no_module_of_the_application_uses_the_network`, `test_the_whole_workflow_works_offline_and_starts_only_r` |
| §18.2 Permissions: files | Paths stored in a project must stay inside its folder; links are not followed out of it. | `test_a_database_path_outside_the_project_is_refused`, `test_links_are_not_followed` |
| §18.2 Permissions: running programs | Only R is started by the application itself, from an absolute path, without a shell, in its own folder, with a short list of environment variables. Python's `platform` module also calls `uname` and `file`. There are no plugins. | `test_the_start_up_check_gives_r_no_secrets_and_an_empty_folder`, `test_r_is_never_taken_from_the_current_folder` |
| §18.3 Credentials | The application asks for none and stores none. Environment variables are not recorded. | `test_the_start_up_check_gives_r_no_secrets_and_an_empty_folder` |
| §18.4 Encryption | Not offered. Archives have checksums, which show damage but do not prove who made the archive (ADR-013). | — |
| §18.5 Logs | The log names the kind of error and the place in the program, not the message, because messages can quote cells and names. It also holds the path of R. | `test_the_log_names_the_error_without_its_message`, `test_nothing_logs_the_text_of_an_error` |

## Problems found and fixed

| # | Problem | Consequence | Now |
|---|---|---|---|
| 1 | Only archives were checked for added or removed database rules; **opening a project folder** was not. | A trigger planted by the sender would have run on every use and could have changed stored results unseen. | Such a project is not opened, upgraded or repaired, and the rule is named. A changed table gives a warning. |
| 2 | **Names were read as HTML** in many labels, message boxes and tooltips. | A dataset or project description containing an image tag made the window load that file. On Windows such a name can be a network address, which would contact that computer (not tried on Windows). Names with `&` or `<` could also be shown wrongly. | Text from a project or file is shown exactly as it is. |
| 3 | An **Excel file** of 0.2 MB could unpack to 200 MB and fill 1.1 GB of memory. | The computer could run out of memory. | Refused before unpacking if it unpacks to more than 1 GB, or if a part over 50 MB is packed more than 200 times. |
| 4 | Damaged XML inside an Excel file gave a technical message. | Unclear, but harmless. | One clear message with the next step. |
| 5 | The **start-up check of R** passed on every environment variable and ran in the current folder. | R, and any code it loads, could see access tokens kept in variables. | Same short list and an empty folder, as for analyses. |
| 6 | R was looked up with the system's usual search, which on Windows includes the **current folder**. | A program named `Rscript` beside a data file could have been started. | Only absolute folders of `PATH` are searched. |
| 7 | The **log** contained complete error messages. | Data values, names and folders in a file that people send with problem reports. | See §18.5 above. |
| 8 | A **damaged stored record** gave an unhandled program error. | The project opened only partly, without an explanation. | One clear message that names the record and the reason. |
| 9 | An **image file** of 0.2 MB could hold a picture of 1,600 million pixels, and it was decoded. | As for Excel files. | Images above 80 million pixels are refused before decoding (an A3 page at 600 dpi has 70 million). |
| 10 | A **damaged Excel file stayed open** after it was refused. | On Windows, an open file cannot be moved or deleted until the application closes (not tried on Windows). | The application opens the file itself and closes it in every case. |

## Checked, no change needed
- **Archives:** unsafe names, links, encrypted or oversized entries, false sizes and altered databases were already refused (ADR-013).
- **Excel files that name other files or multiply their own text:** refused by Python's XML parser (expat 2.8.2). `defusedxml` would add nothing here, so it is not proposed. This depends on expat 2.4.1 or later, and the tests fail if a future Python lacks the protection.
- **Text in graphs and PDF:** formulas in names are not interpreted, and a user's Matplotlib settings have no effect.
- **R scripts:** none runs text from the data as code, installs packages or opens an address.
- **Archive contents:** an exported archive did not contain the user name or the project's folder.
- **Secrets in the repository:** none found by a pattern search of the 460 files that would be committed. The owner's name appears as the copyright holder.
- **Automatic tests on GitHub:** read-only rights, and actions pinned to commits.
- **Dependencies:** the OSV database lists no known vulnerability for the 40 locked Python and R packages (2026-12-19). Repeat before each release with `uv run python scripts/check_known_vulnerabilities.py`. It sends only package names and versions.

The tests are in `tests/integration/test_security.py`, `tests/ui/test_plain_text.py` and `tests/integration/test_archive.py`.

## Remaining limits
- **R is a separate process, not a sandbox.** It has the user's own rights. Only the scripts shipped with the application are run, but a package in the user's R library can run code.
- **Run files contain data.** Each analysis keeps its input inside the project. During a run a private temporary folder holds a copy; after a crash it stays until the system clears it.
- **No signature:** an archive or project folder cannot prove its origin, and altered numbers with matching checksums cannot be recognised.
- **The macOS package contains Qt's network library**, because Qt's own files refer to it. The application does not use it.
- **Bundled libraries** (Qt, expat, SQLite, OpenSSL) are not covered by the lookup.
- **Not tested:** Windows (points 2, 6 and 10 matter most there), a signed and notarised application, and an independent review.
