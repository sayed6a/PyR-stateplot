# PyR stateplot User Guide

For researchers who want to go from a data file to a checked analysis, a figure and a report without writing code.

Names in **bold** are what you see in the window. Keys are given for Windows; on a Mac, use Command instead of Ctrl.

## Before you start

You need **R**, version 4.5 or later, from https://cran.r-project.org. PyR stateplot runs every statistical test in R, as a separate program. Open R once and install the two packages it needs:

`install.packages(c("jsonlite", "mvtnorm"))`

The second one is used only for Dunnett's comparisons.

The line at the bottom of the window says whether R was found. If it was not, open **File › Settings** (on a Mac, the menu with the program's name), click **Browse** and choose `Rscript`, then click **Check**.

You can import data, describe designs and draw some graphs without R. Analyses need it.

## The window

- **Left:** the sections of your project: **Datasets**, **Experiments**, **Analyses**, **Graphs**, **Figures** and **Reports**.
- **Middle:** the list for that section, and below it the item you selected.
- **Right:** the **Inspector**, which shows where the selected item came from.

The toolbar follows the order of the work, from left to right. Everything in it is also in the menus.

## A first analysis, step by step

1. **File › New Project**. Choose a name and a folder. A project is an ordinary folder that holds your data, results and figures.
2. **Data › Import Data**. Choose a CSV or other text file, or an Excel workbook (.xlsx). Check the type of each column and say what each column is for, then click **Import**. Your original file is copied into the project and never changed.
3. **Experiment › New Design from Dataset**. Choose the column that identifies each experimental unit, the group column and the outcome column. Confirm how the units were assigned and measured. If you choose an analysis before there is a design, the app says so and offers to make one.
4. **Analysis › Choose a Method**. Answer three questions. The program names a suitable method, its reasons and its limits. **Open this method** takes you to it.
5. Click **Run in R**. The result appears with effect sizes, intervals, checks for you to review, and a draft text for your manuscript.
6. **Graph › New from Selected Analysis**. Choose a type. The p-values on the graph are those of the stored result.
7. **Figure › New Two-panel Figure**. Arrange saved graphs on a page with its real size.
8. **Report › New from Selected Analysis**, then **Report › Export PDF**.

## Your data

### One row for each measurement

The simplest table has one row for each experimental unit, a column that identifies the unit, a column for the group, and a column for the measured value:

| unit_id | group | response |
|---|---|---|
| U01 | Control | 10 |
| U02 | Control | 11 |
| U07 | Treatment_A | 15 |

If your groups stand side by side in columns, import the file as it is and use **Data › Reshape** with **Wide to long: several columns become rows**.

### Typing a new table

**Data › New Data Table** opens an empty table of the kind you choose:

- **Groups**: one column for each group; each row in a column is one independent unit.
- **Two factors**: one row for each unit, with its level of each factor and its value.
- **Paired / before–after**: one row for each unit, with its two measurements.
- **X–Y and time course**: an X column (dose, time, concentration) and one or more Y columns.
- **Measured variables**: one row for each unit and one column for each variable.
- **Blank**: columns of your own. A column is stored as numbers when every filled cell is a number, and as text otherwise.

A Groups table can have several **Replicates per group**; the Y columns of an X–Y table are replicates too. Then say what the replicate columns are: *separate units* (each column its own culture, animal or plant), or *technical repeats of one unit* (wells, repeated readings). The table cannot be created until you do. Technical repeats are later made into one value per unit with **Data › Summarise Technical Repeats**, which starts with your sets filled in.

Type or paste the cells (paste takes tab-separated cells, as spreadsheets copy them). Write numbers with a point for decimals, and leave a cell empty for a missing value. Nothing you type is changed: a cell that is not a number in a number column, or that starts or ends with a space, is listed under the table, and **Create Table** stays off until every problem is gone. The table is kept as an original file with its checksum, like an imported file, and a later change to it makes a new version.

A Groups or X–Y table has no column naming each unit, so before analysis it becomes one row per unit with **Data › One Row per Unit** (see below). A Paired table already has one row per unit; use **Data › Reshape** if you need its two measurements in one column.

### Importing

- Nothing is guessed silently. You confirm the type of every column, the decimal separator, and the order of day and month in dates.
- Write the codes that mean "no value", such as `NA`, in **Missing-value tokens**.
- A value that does not fit its column stops the import. The message shows the first such values with their row numbers.
- Untick a column to leave it out. The preserved original still holds it.

### Changing data

Data are never overwritten. You can type into the latest version, paste from a spreadsheet, or use the **Data** menu. Each change makes a new version when you save it, and the earlier versions stay.

- **Edit Column Details**: names, roles, units, levels and detection limits.
- **Change Column Type**, **Calculate New Column**, **Filter Rows**, **Reshape**, **Summarise Technical Repeats**, **One Row per Unit**, **Summary Measures**.
- **Check Data Quality** lists missing values, repeated identifiers, categories spelt in two ways and similar findings. It changes nothing.
- **Reproduce This Version** repeats the recorded steps and compares the result.

Removing rows needs a reason, which is kept with the new version.

**Summarise Technical Repeats** is only for repeats of one measurement on the same unit, such as three wells of one sample or a reading taken twice. Tick the repeat columns of a set, name the summary, and choose the mean or the median and what happens when a repeat is missing; nothing is chosen for you. Each set becomes one column with the summary and one with the number of repeats it used, and the step is named in the report. Replicates that are separate units (cultures, animals, plants) are the n of your experiment: do not summarise them.

**One Row per Unit** makes a new dataset from a table with no unit column, such as a Groups or an X–Y table. Each filled cell of the ticked value columns becomes one unit, labelled by its column and row (for example "Group A · row 3"), with its group and its value. Columns you tick on the right, such as X, are repeated beside each value. A blank cell is not a unit: it makes no row, and how many there were and where is kept with the step and named in the report. The unit, group and value columns get their roles, so **Experiment › New Design from Dataset** starts with them chosen. For a table typed in the program, the choices start from the table. Technical repeats must be summarised first; they are not offered as units. For a time course with one column per culture, choose instead that each column is one unit, measured on every row: each column becomes one unit and the time column you keep says the time of each value (see Growth curves from a plate reader below).

**Summary Measures** turns each unit's measurements over time into one value, in a new dataset with one row per unit. Use it for a growth curve or a time course with one row per unit and time. Choose the unit, time and value columns, and the treatment column if there is one. Then choose one measure:

- the value at a chosen time;
- the maximum;
- the time of the maximum (the earliest, if it is reached twice);
- the area under the curve (trapezoid rule);
- the slope (least squares).

Choose what happens when a time is missing: either the summary is left missing, or it uses the times that have a value. Nothing is chosen for you. Whichever you choose, the area is never extended past the first or last time measured. The new dataset keeps the number of times used beside each summary. The units with missing times are kept with the step and named in the report. Choose the measure before you look at the results, and give the reason. The area and the slope need times stored as numbers. Two rows of one unit at one time stop the step: they are never averaged. The new dataset has unit, group and outcome roles, so **New Design from Dataset** and a comparison of groups follow.

## Describing the experiment

A design tells the program what counts as one independent unit. This decides which tests are valid, so it comes before any analysis.

One dataset can have several designs, for example one by group for each outcome, and one of measured variables for a correlation. Each analysis records which design it used.

| Choose | When |
|---|---|
| **Independent groups** | Each unit belongs to one group and was measured once |
| **Paired: each unit measured under both conditions** | For example before and after |
| **Paired: matched units, one per condition** | Two different units were matched beforehand |
| **Two crossed factors** | Two factors, with units in each combination |
| **Measured variables (for correlation and regression)** | Each unit has one or more measured values and no groups. One variable can be described; correlation and regression need two |
| **Repeated measures: each unit measured at several times or conditions** | A growth curve or time course: one row per unit and time, with or without a treatment that each unit keeps throughout |

**An experimental unit is what was assigned to a condition on its own.** Three readings of one sample are one unit, not three. If ten animals shared two cages, and the cages received the treatment, there are two units. The program counts units and never rows, and stops when a unit appears twice.

A repeated-measures design counts each unit once, however many times it was measured. A missing time is listed and never filled in. **Describe the Data** gives the summaries at each time, or at each treatment and time; the same units recur at every time, so these summaries are not independent of one another. The tests do not run on this design directly. Make one value per unit with **Data › Summary Measures** first, then compare the groups. Mixed models are planned.

### Not sure which design? Ask the assistant

**Experiment › Design Assistant** asks about the selected dataset in words. Which column names each unit? Does a unit have several rows, and if so, what differs between them? Which column holds the time, and which holds the group? After each answer it shows the design that fits and why. It reads the table to check the answers, for example whether a group stays the same for each unit, and lists anything that contradicts them. It never changes the data.

When the rows of a unit are repeated readings of the same thing, or different measurements one per row, the assistant names the data step that comes first. It does the same when no column names the units. **Open New Design** fills in the design and its columns. You still choose the outcome, read the independence statement and create the design there.

### Growth curves from a plate reader

A plate reader often exports one row per time and one column per well. Wells of one culture are technical repeats of one unit, not separate units. Make one value per culture first with **Data › Summarise Technical Repeats**. Then use **Data › One Row per Unit** and choose that each column is one unit, measured on every row, keeping the time column. Each culture becomes one unit with its group, and a missing reading leaves a gap that is never filled in.

To compare groups you need more than one independently grown culture per group, for example from repeated experiments. With one culture per group, the curves can be described and drawn, but no test is offered.

Nested samples and blocks are not supported yet. Calculating one value for each unit first, for example its mean, is often a valid way out. Ask a statistician if you are unsure.

## Analyses

| Question | Command | What it offers |
|---|---|---|
| What do the data look like? | **Describe the Data** | n, mean, SD, median, quartiles and an interval of the mean. No test |
| Do two groups or conditions differ? | **Compare Two Groups** | Welch's or Student's t-test, Mann–Whitney; paired t-test or Wilcoxon for pairs |
| Do three or more groups differ? | **Run One-way ANOVA** | Welch with Games–Howell, or classical with Tukey HSD or Dunnett |
| The same, by ranks | **Run Kruskal–Wallis Test** | Dunn's comparisons with Holm's adjustment |
| Do two factors act, alone or together? | **Run Two-way ANOVA** | Both effects and their interaction, Type II or III |
| Do two variables go together? | **Run Correlation** | Pearson or Spearman |
| How does a response change with other variables? | **Run Linear Regression** | One or more numeric predictors |

Please keep in mind:

- **Decide the method before you look at the results.** **Choose a Method** uses only your design and your answers. It never looks at the measured values.
- Missing values stop a test. **Describe the Data** counts them instead. Where a test may leave units out, you choose this before the run, and the units are listed with the result.
- The checks below a result, such as Shapiro–Wilk, are for you to review. They never change the method.
- **A completed run is not a reviewed result.** Each result stays marked as not reviewed.
- **Run Again** makes a new revision. Earlier revisions stay.

## Graphs

A graph of an analysis is linked to one stored result. It never calculates a test itself. If the analysis has been run again, the graph says so and offers the newer revision.

- From an analysis: **Individual values**, **Box plot**, **Means with error bars**, **Bar graph of means**, **Paired values** or **Scatter plot**. Only the types that suit the analysis are offered.
- From **Describe the Data** of a repeated-measures design: **Values over time**. It draws each unit's curve as a thin line, which breaks where a value is missing. It also draws the stored mean at each time, with SD, SEM or a 95% confidence interval. The times are placed by their values, or one step apart when they are words. No test is shown, because the same units were measured at every time.
- From a dataset, with **Graph › New from Dataset**: also **Line graph**, **Histogram** and **Heatmap**, without statistics.

Some graphs are refused on purpose: bars that do not start at zero, means after a Kruskal–Wallis test, and lines that would join several values at one position. The message says what to use instead. Means after a Mann–Whitney test are drawn with a note that the test compared ranks.

The draft legend states what the points, lines and bars mean, and how many units there are. A graph of a dataset counts rows instead, which are not necessarily independent units.

**Graph › Export Graph** writes PDF, SVG, PNG or TIFF. A description file beside each export says which data and which result it shows.

## Figures

A figure is a page measured in millimetres. Add graphs, images, text, panel labels and shapes. Drag them, or type their position and size.

- Hold Shift to select several objects. Then **Align**, **Distribute** or **Group** them.
- Text keeps the size that you set, so set the page to the width your journal asks for.
- A line on an image is not a calibrated scale bar. Use one from your microscope's software.

## Reports

A report is a list of blocks: your own text, and methods, results, tables, graphs and figures linked to stored results. No number is copied, so none can go out of date unnoticed.

- Methods and results start as drafts, and the PDF says so. Type in one to make it your own text.
- **Only you can add** lists what the program cannot know, such as ethics approval or how the sample size was chosen.
- Warnings must be accepted before the export. They are listed in the file written beside the PDF and, if the report has a **Reproducibility** block, printed there.

Reports are exported as PDF only.

## Sharing and keeping a project

- **File › Export Archive** writes the whole project into one checked ZIP file. It contains your original data and is **not encrypted**, so share it only with people who may see the data.
- **File › Import Archive** checks an archive completely before opening it, and never overwrites a project.
- **File › Check Project** finds missing or changed files and can repair an interrupted save.
- Keep projects on a local disk and not in a folder that a cloud service synchronises while you work.
- A project can be open in only one window at a time.

Earlier versions of the program cannot open a project that a newer version has upgraded. A backup is made first.

## Using the keyboard

| Keys | Use |
|---|---|
| Tab, Shift+Tab | Next or previous control; a blue ring shows which one |
| Arrow keys | Move inside a table, a list or a bar between panes |
| Space, Return or F2 | Use the box or button in a table cell |
| Ctrl+1 to Ctrl+6 | Go to a section |
| F6, Shift+F6 | Next or previous pane |
| Ctrl+S | Save the graph, figure or report in front |
| Ctrl+Z | Undo in the data table, figure or report in front |
| Ctrl+Down, Ctrl+Up | Next or previous object of a figure; with Shift, add it to the selection |

## When something does not work

| What you see | What to do |
|---|---|
| R was not found | Open **File › Settings** and choose `Rscript` |
| A package is missing in R | Run the `install.packages` line from the start of this guide in R |
| A group needs at least two units | The group has too few independent units for a test. This cannot be repaired by counting repeated readings |
| The project is open elsewhere | Close the other window. After a crash, the project is free again |
| The program says that a file was changed or is missing | **File › Check Project**, then **Find Files in Folder** |
| A project cannot be opened | Import your latest archive as a new project |

The program keeps a log without data values or names. On a Mac it is in your Library folder, under `Application Support/PyR stateplot/logs`; on Windows under `AppData\Roaming\PyR stateplot\logs`.

## What to report in a publication

Name the version of PyR stateplot and of R, the method, what one experimental unit was, and how many there were in each group. The report's **Reproducibility** block lists versions, revisions and checksums. How to cite the program is in its file `CITATION.cff`.

## Limits you should know

- The methods were compared with independent implementations, published examples and certified values where these were available. **They have not yet had an independent scientific review.**
- The program cannot know whether your design was sound, whether units were really independent, or whether a difference matters in your field.
- It does not yet offer mixed models, analyses of repeated measures other than summary measures, survival analysis, tests for counts or categories, or sample-size planning.
- It connects to no network and sends nothing. Web addresses in this guide open in your browser only if you click them.
