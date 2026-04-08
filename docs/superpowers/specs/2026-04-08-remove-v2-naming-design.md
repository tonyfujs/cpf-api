---
title: Remove v2 naming convention
date: 2026-04-08
status: approved
---

# Remove v2 naming convention

## Context

During the v2 API refactoring, new modules (`utils2.py`, `analysis2.py`) and a new
entry point (`preprocess_data_v2`) were created in parallel with the legacy v1
code path. The legacy endpoint has since been removed, leaving the `2`/`_v2`
suffixes as historical noise that no longer distinguishes anything.

This spec removes the `v2` convention from the codebase so file names and
symbols reflect the current single-endpoint reality.

## Goals

- Eliminate `v2` / `2` suffixes from source files, test files, and function
  names that are part of the live API.
- Give the v2-specific helpers in `utils2.py` a semantic home that reflects
  what they actually do.
- Keep the refactor purely mechanical: no behavior changes, no logic edits.

## Non-goals

- No changes to function internals or test assertions.
- No changes to `src/utils.py` — it stays as-is (pure Excel-formula primitives).
- No rewriting of historical documents (`docs/v2-refactoring-spec.md`,
  `docs/superpowers/plans/2026-03-27-v2-api-refactoring.md`). Those are records
  of the migration and renaming them would distort history.

## Design

### Renames

**Files:**

| Before | After |
|---|---|
| `src/utils2.py` | `src/benchmarking.py` |
| `src/analysis2.py` | `src/analysis.py` |
| `tests/test_utils2.py` | `tests/test_benchmarking.py` |
| `tests/test_analysis2.py` | `tests/test_analysis.py` |

**Symbols:**

| Before | After |
|---|---|
| `preprocess_data_v2` | `preprocess_data` |
| `_build_sector_means_v2` | `_build_sector_means` |

`src/utils.py` and `tests/test_utils.py` are unchanged.

### Rationale for `benchmarking.py`

The 5 functions currently in `utils2.py` all exist to support benchmarking a
country against peer groups:

- `resolve_country_window` — resolve a country's best year for an indicator
- `build_global_percentile_rank_table` — build the PR table across all countries
- `compute_all_group_mean_percentiles` — mean PRs across income groups + region
- `classify_relative_performance` — label a score vs. peers
- `compute_benchmark_score` — end-to-end score given country + group members

`benchmarking.py` captures that purpose and keeps `utils.py` focused on raw
Excel-formula primitives.

### Import and call-site updates

- `main.py`:
  - Line 34: `from src.analysis2 import preprocess_data_v2`
    → `from src.analysis import preprocess_data`.
  - Line 106: update the `preprocess_data_v2(...)` call site to `preprocess_data(...)`.
- `src/analysis.py` (post-rename):
  - `from src.utils2 import ...` → `from src.benchmarking import ...`.
  - Rename the internal helper `_build_sector_means_v2` (definition + call site).
- `tests/test_analysis.py`, `tests/test_benchmarking.py`: update imports to the
  renamed modules and function.
- `src/__init__.py` is empty — no re-exports to update. Confirmed during review.

### Documentation updates (live docs only)

**`CLAUDE.md`** — comprehensive sweep; every occurrence of `utils2`,
`analysis2`, `_v2`, or `preprocess_data_v2` must be updated. Known hit locations
(verified via grep): lines 20, 21, 23, 42, 48, 49, 92, 143, 215, 268, 270, 273,
274, 380, 381. Key edits:
- Architecture tree diagram and bullets (lines 20–49): file names and
  function name; remove "v2-specific" phrasing and the "runs full v2 analysis"
  line.
- "Adding or Modifying Indicators" section (line 92): update file list.
- Unit Testing section (lines 143, 215, 268, 270, 273–274): update file
  names, function name, and example code.
- Coverage table (lines 380–381): rename module entries.
- Final verification grep must show zero remaining hits in `CLAUDE.md`.

**`README.md`** — contains many live v2 references that must be updated:
- `src/analysis2.py` header and description (line ~135)
- `preprocess_data_v2()` references (line ~137)
- `_build_sector_means_v2()` references (lines ~141, 175, 289)
- `src/utils2.py` section header (line ~144)
- Mermaid diagram subgraph labels `"analysis2.py"` / `"utils2.py"` and
  node labels `PP2["preprocess_data_v2()"]`, `BSM2["_build_sector_means_v2()"]`
  (lines ~173–179)
- "used by the v2 endpoint" phrasing (line ~121)
- step headers referring to `_build_sector_means_v2` / `preprocess_data_v2`
  (lines ~289, 293)

`README.html` is a generated artifact; regenerate from `README.md` as usual, or
leave as-is for a follow-up render (not blocking).

**`src/data_inputs.py`** — two stale docstring references (not code):
- Line 7 module docstring: `"...computed from those two sheets in analysis2.py"`
  → `analysis.py`.
- Line 64 docstring: `"""Build the v2 indicator metadata dict..."""`
  → remove `v2`.

**`.claude/skills/learning-opportunities/resources/orientation.md`** — live Claude
skill resource with many references (lines 16, 22, 23, 34, 42, 50, 55, 58, 66, 67)
to `src/analysis2.py`, `src/utils2.py`, `preprocess_data_v2()`, and
`_build_sector_means_v2()`. Update all of them.

### Deployment / manifest updates (confirmed present)

Both of these files contain live references and **must** be updated:

- **`.posit/publish/deployments/deployment-MFAC.toml`** — references `src/analysis2.py`
  (line ~29) and `src/utils2.py` (line ~34).
- **`manifest.json`** — entries for `src/analysis2.py`, `src/utils2.py`,
  `tests/test_analysis2.py`, `tests/test_utils2.py` (with their associated
  `__pycache__/*.pyc` paths). Update `.py` entries; `.pyc` entries will be
  regenerated on deploy but should be updated or pruned as part of the same edit
  for consistency.

### Explicitly out of scope

- **Historical docs** — `docs/v2-refactoring-spec.md`,
  `docs/superpowers/plans/2026-03-27-v2-api-refactoring.md`, and their generated
  `.html` siblings. These are records of the migration and must stay unchanged.
- **`.claude/settings.local.json`** — machine-local permissions file containing
  strings like `src/analysis2.py` inside permitted-command entries. Machine-local,
  not part of the live codebase. The user can update it manually if desired; the
  refactor will not touch it.

## Verification

1. **`pytest` passes** with no new failures and the same test count (modulo files
   being renamed, not removed). This is the primary success criterion.
2. **Residual-reference grep** across live files:
   ```
   grep -rn -E "utils2|analysis2|_v2|preprocess_data_v2|_build_sector_means_v2" \
     --include="*.py" --include="*.md" --include="*.toml" --include="*.json" \
     --exclude-dir=docs/superpowers/plans \
     --exclude-dir=docs/superpowers/specs \
     --exclude-dir=__pycache__ \
     .
   ```
   The only hits should be in the explicitly out-of-scope files
   (`docs/v2-refactoring-spec.md`, the 2026-03-27 plan, generated `.html`
   artifacts, and `.claude/settings.local.json`).
