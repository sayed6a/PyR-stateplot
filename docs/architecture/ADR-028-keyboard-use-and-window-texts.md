# ADR-028 — Keyboard use, and the texts of the window apart from the code (M9)

- **Status:** Accepted and implemented (2026-12-19; macOS only; Windows not run; not reviewed by the owner).
- **Date:** 2026-12-19
- **Related:** ADR-001 (desktop shell), ADR-026 (figures), ADR-027 (reports); PRD v1.0 §17.4 and §17.5; Release 1 scope, "Quality"

## Context

Release 1 needs "keyboard navigation and focus states (§17.4); UI strings kept separate from code (§17.5)". Translations and a screen-reader audit are outside Release 1.

A walk through every view and dialog with the Tab key found these problems:

- On macOS, Tab reached only text fields and lists, unless the user had changed a system setting.
- With all controls reachable, as on Windows, Tab was trapped in the first table of every main view.
- Data and result tables kept the Tab key, so the controls after them could not be reached.
- Seven of the 25 dialogs opened with the keyboard on a button or on their last field, so the next Tab skipped the other fields.
- It was hard to see which control had the keyboard.
- Sorting a column, selecting objects of a figure and moving the bars between panes needed a mouse.
- About 20 controls had no name, and several menu letters were used twice.

## Decision 1: Tab reaches every control, on every system

- The application sets Qt's Tab behaviour to "all controls" at the start, whatever the system setting.
- Tab leaves a table. The arrow keys move inside it.
- A table with boxes or buttons in its cells is one stop. The arrow keys choose a cell; Space, Return or F2 uses its box or button.
- The order follows the layout on the screen, and a dialog opens at its first control.
- A control that receives the keyboard is scrolled into view.

**Correction, 2026-12-20.** The first version read the order with Qt's `itemAt`. That makes Python objects for the empty spaces of a layout too. Qt deletes such spaces without telling Python, and a new control could then be taken for an old space. Building the window failed in 3 of 20 test runs. The order is now read without `itemAt`, and a test forbids the call in the window code.

## Decision 2: a ring shows where the keyboard is

A blue frame is drawn around the control that has the keyboard, above the window's content. It looks the same for every kind of control. After a mouse click it appears only in text fields, where typing goes next.

## Decision 3: every command has a way without a mouse

| Keys (Command instead of Ctrl on macOS) | Use |
|---|---|
| Ctrl+1 to Ctrl+6 | Go to a section |
| F6, Shift+F6 | Next or previous pane |
| Ctrl+S | Save the graph, figure or report in front |
| Arrow keys on a bar between panes | Make the pane wider or narrower |
| Ctrl+Down, Ctrl+Up on the page of a figure | Select the next or previous object; with Shift, add it to the selection |

- The new **View** menu holds the sections, the panes and the order of the list. Sorting a data column is in the **Data** menu.
- Every toolbar command is also in a menu, so the toolbar is not a Tab stop.
- Menu letters are unique within each menu. This changed some of them, for example **Experiment** is now Alt+X.

## Decision 4: the English text is the key of a standard catalogue

- Every text of the window goes through `tr` or `trn` in `presentation/texts.py`. They use Python's own `gettext`, so there is no new dependency.
- `presentation/locale/pyr-stateplot.pot` lists all 967 texts for translators. `scripts/update_window_texts.py` writes it, and a test fails when it is out of date.
- A translation is a file in the usual gettext format. It needs no change in the code. A translation with a wrong placeholder falls back to English instead of stopping the window.
- Sentences are whole texts with named values, never put together from parts. Plurals use the forms of the language.

**How we read "separate UI strings from code":** the English text still stands in the code, as the key. What is separate is the catalogue from which the window's text is taken. A file with invented keys would separate the two completely, but the code would be harder to read, and a missing key would show the key to the user. If the owner reads §17.5 more strictly, this decision has to be reopened.

## Decision 5: texts of the scientific core stay in English

Messages, method names, rules and labels that come from the domain and the services are not in the catalogue. Results, reports and archives store them, and a stored record must not depend on the language of the window. Two terms that the window hands to a design, "experimental unit" and "independent experimental unit", are left out for the same reason.

## Alternatives not chosen

- **Qt's own translation system (`tr`, `.ts`, Linguist):** made for Qt, but the texts would depend on the toolkit (ADR-001), and translators would need Qt's file format.
- **Relying on the system's Tab setting on macOS:** usual for Mac programs, but a user who has not changed the setting cannot reach the buttons with Tab.
- **The ring through the style sheet:** simpler, but it changes the size of controls and has to be repeated for each kind.

## How it is tested

- `tests/ui/test_keyboard.py` walks through every view and dialog with Tab, in both directions. Each control must be reached, be in sight, have a name and show the ring. Each dialog must open at a field and reach its closing buttons last.
- `tests/unit/test_window_texts.py` checks the catalogue, the placeholders, plurals and the fallback, and looks for texts outside `tr`.
- `tests/ui/test_texts_shown.py` opens the window in an invented test language that marks each text. An unmarked text must come from the data, the scientific core or Qt itself.

## Limitations

- Tested without a screen (Qt's offscreen mode) on macOS. Windows was not run, and nobody has yet worked with the keyboard in the visible window. On macOS the system's own frame around a text field may appear together with the ring.
- No audit with a screen reader. Controls have names, but nothing was listened to.
- Drawing a frame to select objects, and dragging, stay mouse actions. Their results can be reached with the keyboard: selecting one by one, and typing positions and sizes.
- No translation is included, and there is no choice of language in Settings. Qt's own buttons, such as Cancel, would need Qt's translation files.
- Identical English words share one entry, so a language that needs two words for them cannot have both yet.
- Numbers and dates are not shown in the local format. The scaling of the interface (§17.4) was not examined in this slice.
