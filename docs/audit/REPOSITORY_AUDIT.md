# Repository audit

- **Audit date:** 2026-11-13
- **Prompt:** `prompts/00_REPO_AUDIT_AND_READINESS.md`
- **Repository root:** the project folder (then named `Pyr plotstate`) on the owner's Mac
- **Scope:** read-only audit. No packages installed, no application code written.

## 1. State found

| Item | Finding |
|---|---|
| Git repository | **No.** `git status` exits 128 (`not a git repository`). No branches, history, remote or CI. |
| Source code | None. |
| `pyproject.toml`, `uv.lock`, `.python-version` | None. |
| Tests, migrations, CI workflows | None. |
| `docs/PROJECT_STATE.md`, ADRs, `CHANGELOG.md` | None. |
| Existing content | One folder, `prompt/`, holding the instruction pack and both PRDs. |

Contents of `prompt/` at audit start:

```text
prompt/
├── PRD_v1.0_Scientific_Analysis_Studio.md                     (55,722 bytes)
├── PRD_v1.1_Prototype_Implementation_Specification.md         (56,017 bytes)
└── Scientific_Analysis_Studio_Claude_Pack/
    ├── CLAUDE.md, MASTER_PROMPT.md, README.md
    ├── docs/product/   (the same two PRDs)
    ├── docs/templates/ (ADR_TEMPLATE.md, PROJECT_STATE_TEMPLATE.md)
    └── prompts/        (00 audit, P0–P8)
```

The two PRD copies inside the pack are byte-identical to the two at `prompt/` top level (`cmp` exit 0 for both).

## 2. Changes made during the audit

The pack README (steps 1–2) requires the pack to sit at the repository root so that `CLAUDE.md` is loaded and the `docs/product/...` paths in every prompt resolve. That step had not been done, so it was done as part of this audit, by copy with no-overwrite (`cp -n`). Nothing under `prompt/` was moved, edited or deleted.

Copied to the repository root:

- `CLAUDE.md`, `MASTER_PROMPT.md`
- `docs/product/PRD_v1.0_Scientific_Analysis_Studio.md`
- `docs/product/PRD_v1.1_Prototype_Implementation_Specification.md`
- `docs/templates/ADR_TEMPLATE.md`, `docs/templates/PROJECT_STATE_TEMPLATE.md`
- `prompts/00_REPO_AUDIT_AND_READINESS.md`, `prompts/P0_…` to `prompts/P8_…` (10 files)

Not copied: the pack's `README.md`, because P0 creates the project's own `README.md` and the pack README describes the pack, not the application.

Created:

- `docs/audit/REPOSITORY_AUDIT.md` (this file)
- `docs/audit/ENVIRONMENT_AUDIT.md`
- `docs/audit/PRD_CONFLICTS_AND_OPEN_DECISIONS.md`

## 3. Consequences for P0

1. **`prompt/` is now a redundant third copy** of the PRDs and pack. It should be deleted or git-ignored by the product owner once the root copies are accepted; the audit did not remove it. Until then there is a risk of editing the wrong copy. The root copies are the ones the prompts reference.
2. **Git must be initialised** before P0 can produce a tracked lockfile or CI. This is a P0 action and needs the owner's go-ahead, as does creating any GitHub remote.
3. **No CI is possible without a remote.** P0 can write the workflow files, but they cannot run, so Windows status will be `NOT RUN` until a remote exists.
4. **The folder name contains a space** (`Pyr plotstate`). Every script, subprocess call and CI step must quote paths; R and Python subprocess calls must use argument lists (already required by the PRD).
5. **Product name.** At audit time the PRDs named the product "Scientific Analysis Studio" (package `scientific_studio`, entry point `scientific-studio`). On 2026-11-13 the product owner named it **PyR stateplot**. The root copies of `CLAUDE.md`, `MASTER_PROMPT.md`, both PRDs and the prompts were updated: display name `PyR stateplot`, distribution and command `pyr-stateplot`, Python package `pyr_stateplot`. PRD file names were left unchanged. See OD-1.
6. **`.DS_Store` files exist** in the root and under `prompt/`; `.gitignore` in P0 must exclude them.

## 4. Requirement status

Nothing in either PRD is implemented. Every requirement is `Planned`.

## 5. Confirmed prototype workflow and milestone order

From PRD v1.1 §1 and §19, the prototype proves one workflow: launch → create folder project → SQLite + manifest → import synthetic CSV → preserve raw file + Parquet copy → register columns and design → validate → one-way ANOVA + Tukey HSD in a separate R process → validate result → Matplotlib graph → persist graph and analysis → two-panel figure → PDF + raster export → close/reopen → verify → ZIP export, extract, reopen.

Order: **00 audit → P0 foundation → P1 project/database → P2 import/storage → P3 experimental design → P4 R statistics → P5 graph/figure → P6 archive/recovery → P7 Tauri spike → P8 architecture decision.** One milestone per request, stopping at each exit gate. Full MVP work is not authorised until the P8 ADR is approved.
