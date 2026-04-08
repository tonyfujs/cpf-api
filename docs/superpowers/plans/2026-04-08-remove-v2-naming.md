# Remove v2 Naming Convention Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Remove the `v2` / `2` naming convention from live code, tests, docs, and deployment manifests so file and symbol names reflect the current single-endpoint reality.

**Architecture:** Pure mechanical refactor. Two code-level rename tasks (one per module) are executed as atomic commits that keep `pytest` green at every checkpoint. Downstream tasks update docs and deployment manifests. Historical documents (`docs/v2-refactoring-spec.md`, `docs/superpowers/plans/2026-03-27-v2-api-refactoring.md`) are preserved unchanged.

**Tech Stack:** Python 3, FastAPI, pytest, git. `git mv` is used for file renames to preserve history.

**Spec:** `docs/superpowers/specs/2026-04-08-remove-v2-naming-design.md`

---

## Ground rules

- **No behavior changes.** Every task is a rename or doc edit. Do not "clean up" anything adjacent.
- **Tests must remain green after every code-level commit** (Tasks 1 and 2). If `pytest` fails, do not commit — fix first.
- **Use `git mv`** for file renames so history is preserved.
- **Do NOT touch out-of-scope files:**
  - `docs/v2-refactoring-spec.md` and its `.html` sibling
  - `docs/superpowers/plans/2026-03-27-v2-api-refactoring.md` and its `.html`/`_files` siblings
  - Any other file under `docs/superpowers/plans/` or `docs/superpowers/specs/`
  - `.claude/settings.local.json`
  - Anything in `__pycache__/`
- If you see a `v2` reference that is NOT listed in this plan and NOT in the out-of-scope list, STOP and surface it to the user before editing.

## Pre-flight: baseline green tests

- [ ] **Step 0.1: Confirm clean working tree relative to refactor scope**

Run: `git status --short`
Expected: may show the spec file and unrelated pre-existing modifications; must NOT show any edits to `src/utils2.py`, `src/analysis2.py`, `tests/test_utils2.py`, `tests/test_analysis2.py`, `main.py`.

- [ ] **Step 0.2: Run the full test suite to establish a green baseline**

Run: `pytest`
Expected: all tests pass. Record the test count. If tests fail, STOP — the refactor must start from green.

---

## Task 1: Rename `utils2.py` → `benchmarking.py` (atomic)

This task is a single atomic commit. Tests must be green before AND after the commit.

**Files:**
- Rename: `src/utils2.py` → `src/benchmarking.py`
- Rename: `tests/test_utils2.py` → `tests/test_benchmarking.py`
- Modify: `src/analysis2.py` (import only — the file itself is renamed in Task 2)
- Modify: `tests/test_benchmarking.py` (post-rename, update import)

- [ ] **Step 1.1: Rename the source file with git mv**

Run: `git mv src/utils2.py src/benchmarking.py`

- [ ] **Step 1.2: Rename the test file with git mv**

Run: `git mv tests/test_utils2.py tests/test_benchmarking.py`

- [ ] **Step 1.3: Update the import inside `src/analysis2.py`**

In `src/analysis2.py`, find the `from src.utils2 import (...)` block (around line 34) and change `src.utils2` to `src.benchmarking`. Do NOT change the imported names.

Verify with Grep: `utils2` in `src/analysis2.py` — expected: no hits.

- [ ] **Step 1.4: Update the import inside `tests/test_benchmarking.py`**

In `tests/test_benchmarking.py`, change `from src.utils2 import (...)` to `from src.benchmarking import (...)`. Do NOT change the imported names.

Verify with Grep: `utils2` in `tests/test_benchmarking.py` — expected: no hits.

- [ ] **Step 1.5: Run tests to verify green**

Run: `pytest`
Expected: all tests pass, same count as Step 0.2.

- [ ] **Step 1.6: Commit**

```bash
git add src/benchmarking.py src/utils2.py src/analysis2.py tests/test_benchmarking.py tests/test_utils2.py
git commit -m "refactor: rename utils2 to benchmarking

Module renamed to reflect its semantic purpose (peer-group
benchmarking helpers). No behavior changes."
```

Verify: `git log -1 --stat` should show the two renames plus the two import-only edits.

---

## Task 2: Rename `analysis2.py` → `analysis.py` and drop `_v2` suffixes (atomic)

This task is a single atomic commit. It renames the module file, renames two symbols inside it (`preprocess_data_v2` → `preprocess_data`, `_build_sector_means_v2` → `_build_sector_means`), updates the call site in `main.py`, renames the test file, and updates all imports. Tests must be green after the commit.

**Files:**
- Rename: `src/analysis2.py` → `src/analysis.py`
- Rename: `tests/test_analysis2.py` → `tests/test_analysis.py`
- Modify: `src/analysis.py` (post-rename — symbol renames and docstring header)
- Modify: `main.py` (import and call site)
- Modify: `tests/test_analysis.py` (post-rename — import + any test references to `preprocess_data_v2`)

- [ ] **Step 2.1: Rename the source file with git mv**

Run: `git mv src/analysis2.py src/analysis.py`

- [ ] **Step 2.2: Rename the test file with git mv**

Run: `git mv tests/test_analysis2.py tests/test_analysis.py`

- [ ] **Step 2.3: Rename symbols inside `src/analysis.py`**

In `src/analysis.py`, rename the two symbols at their definitions AND any internal call sites:
- `preprocess_data_v2` → `preprocess_data` (definition around line 122)
- `_build_sector_means_v2` → `_build_sector_means` (definition around line 57; called around line 267)

Also update the module docstring header (lines 1–16): change `analysis2.py` → `analysis.py`, "v2 orchestration function" → "orchestration function", and `preprocess_data_v2(...)` → `preprocess_data(...)`.

Verify with Grep: `_v2|preprocess_data_v2|_build_sector_means_v2|analysis2` in `src/analysis.py` — expected: no hits.

- [ ] **Step 2.4: Update `main.py` import and call site**

In `main.py`:
- Line 34: `from src.analysis2 import preprocess_data_v2` → `from src.analysis import preprocess_data`
- Line ~106: `preprocess_data_v2(...)` → `preprocess_data(...)` (only the call site; arguments unchanged)

Verify with Grep: `analysis2|preprocess_data_v2` in `main.py` — expected: no hits.

- [ ] **Step 2.5: Update `tests/test_analysis.py`**

In `tests/test_analysis.py`:
- Change `from src.analysis2 import preprocess_data_v2` → `from src.analysis import preprocess_data`
- Replace every call to `preprocess_data_v2(...)` with `preprocess_data(...)` (arguments unchanged)
- If any test function is named `test_preprocess_data_v2_*`, rename it to `test_preprocess_data_*`

Verify with Grep: `analysis2|preprocess_data_v2|_v2` in `tests/test_analysis.py` — expected: no hits.

- [ ] **Step 2.6: Run tests to verify green**

Run: `pytest`
Expected: all tests pass, same count as Step 0.2.

If any failure mentions `ImportError` or `AttributeError`, re-run Grep across `src/`, `tests/`, and `main.py` for `analysis2|preprocess_data_v2|_build_sector_means_v2` and fix before committing.

- [ ] **Step 2.7: Commit**

```bash
git add src/analysis.py src/analysis2.py tests/test_analysis.py tests/test_analysis2.py main.py
git commit -m "refactor: rename analysis2 to analysis and drop _v2 suffixes

Renames src/analysis2.py to src/analysis.py, renames
preprocess_data_v2 to preprocess_data and _build_sector_means_v2
to _build_sector_means, and updates the main.py import and call
site. No behavior changes."
```

---

## Task 3: Update `CLAUDE.md`

**Files:**
- Modify: `CLAUDE.md`

- [ ] **Step 3.1: Sweep CLAUDE.md for all v2 references**

Run Grep: pattern `utils2|analysis2|_v2|preprocess_data_v2` in `CLAUDE.md` — note every hit.

- [ ] **Step 3.2: Update the Architecture tree diagram and bullets (lines ~20–49)**

Apply these substitutions in CLAUDE.md:
- `utils2.py        # Layer 2 – Pure functions: v2-specific helpers` → `benchmarking.py   # Layer 2 – Pure functions: peer-group benchmarking helpers`
- `analysis2.py     # Layer 3 – Orchestration: runs full v2 analysis for one country` → `analysis.py      # Layer 3 – Orchestration: runs full analysis for one country`
- `main.py            # FastAPI app: thin HTTP wrapper around analysis2.preprocess_data_v2()` → `main.py            # FastAPI app: thin HTTP wrapper around analysis.preprocess_data()`
- `**`src/utils2.py`** – v2-specific pure helpers:` → `**`src/benchmarking.py`** – peer-group benchmarking helpers:`
- `**`src/analysis2.py`** – single orchestration entry point:` → `**`src/analysis.py`** – single orchestration entry point:`
- `- `preprocess_data_v2(data, ref, ...)` → `- `preprocess_data(data, ref, ...)`

- [ ] **Step 3.3: Update the "Adding or Modifying Indicators" section (line ~92)**

Change `No changes to `utils.py`, `utils2.py`, or `analysis2.py` are needed...` → `No changes to `utils.py`, `benchmarking.py`, or `analysis.py` are needed...`

- [ ] **Step 3.4: Update the Unit Testing section (lines ~143, 215, 268, 270, 273–274)**

- `test_analysis2.py        # Orchestration tests with synthetic data` → `test_analysis.py         # Orchestration tests with synthetic data`
- Add a line for `test_benchmarking.py     # Benchmarking helper tests` in the same tree if it's not already present.
- `For `analysis2.py` integration tests` → `For `analysis.py` integration tests`
- `#### 2. `test_analysis2.py` — Orchestration` → `#### 2. `test_analysis.py` — Orchestration`
- `Test `preprocess_data_v2` end-to-end` → `Test `preprocess_data` end-to-end`
- In the example code block (around lines 273–274): `def test_preprocess_data_v2_returns_four_keys` → `def test_preprocess_data_returns_four_keys`, and `result = preprocess_data_v2(` → `result = preprocess_data(`
- `validated at the `utils.py` / `utils2.py` level` → `validated at the `utils.py` / `benchmarking.py` level`

- [ ] **Step 3.5: Update the Coverage table (lines ~380–381)**

- `| `src/utils2.py` | 90%+ | Pure v2 helpers composed from `utils.py` primitives |` → `| `src/benchmarking.py` | 90%+ | Peer-group benchmarking helpers composed from `utils.py` primitives |`
- `| `src/analysis2.py` | 80%+ | ...` → `| `src/analysis.py` | 80%+ | ...`

- [ ] **Step 3.6: Verify CLAUDE.md is clean**

Run Grep: `utils2|analysis2|_v2|preprocess_data_v2` in `CLAUDE.md` — expected: no hits.

- [ ] **Step 3.7: Commit**

```bash
git add CLAUDE.md
git commit -m "docs(CLAUDE.md): remove v2 naming references"
```

---

## Task 4: Update `README.md`

**Files:**
- Modify: `README.md`

- [ ] **Step 4.1: Sweep README.md for all v2 references**

Run Grep: `utils2|analysis2|_v2|preprocess_data_v2|_build_sector_means_v2|v2 endpoint` in `README.md` — note every hit and its line number.

- [ ] **Step 4.2: Apply substitutions**

For every hit from Step 4.1, apply the corresponding substitution:

| Pattern | Replacement |
|---|---|
| `src/analysis2.py` | `src/analysis.py` |
| `src/utils2.py` | `src/benchmarking.py` |
| `analysis2.py` (in prose, Mermaid labels) | `analysis.py` |
| `utils2.py` (in prose, Mermaid labels) | `benchmarking.py` |
| `preprocess_data_v2()` | `preprocess_data()` |
| `preprocess_data_v2` | `preprocess_data` |
| `_build_sector_means_v2()` | `_build_sector_means()` |
| `_build_sector_means_v2` | `_build_sector_means` |
| `used by the v2 endpoint` | `used by the endpoint` |
| Mermaid node label `PP2["preprocess_data_v2()"]` | `PP["preprocess_data()"]` (or keep id `PP2` if renaming the id would cascade to edge declarations — in that case only change the label text, not the id) |
| Mermaid node label `BSM2["_build_sector_means_v2()"]` | same rule as above |

Be careful with Mermaid node **ids** (`PP2`, `BSM2`): these can appear in edge declarations (e.g., `PP2 --> BSM2`). Safest approach: only edit the label text between `[" "]`, leaving the id strings (`PP2`, `BSM2`) unchanged. An id is an internal identifier and does not need to match the displayed label.

- [ ] **Step 4.3: Verify README.md is clean**

Run Grep: `utils2|analysis2|_v2|preprocess_data_v2|_build_sector_means_v2|v2 endpoint` in `README.md` — expected: no hits. (Mermaid ids `PP2`/`BSM2` that don't match those patterns are fine.)

- [ ] **Step 4.4: Commit**

```bash
git add README.md
git commit -m "docs(README): remove v2 naming references"
```

Note: `README.html` regeneration is not part of this plan. It will be regenerated on the next Quarto render pass.

---

## Task 5: Update `src/data_inputs.py` docstrings

**Files:**
- Modify: `src/data_inputs.py` (docstring edits only — no code changes)

- [ ] **Step 5.1: Fix the module docstring (line ~7)**

Find `"...computed from those two sheets in analysis2.py."` and change `analysis2.py` → `analysis.py`.

- [ ] **Step 5.2: Fix the `build_indicator_metadata` docstring (line ~64)**

Find `"""Build the v2 indicator metadata dict..."""` and remove `v2 ` so it reads `"""Build the indicator metadata dict..."""`.

- [ ] **Step 5.3: Verify and run tests**

Run Grep: `analysis2|v2` in `src/data_inputs.py` — expected: no hits.
Run: `pytest tests/test_data_inputs.py -v`
Expected: all tests pass.

- [ ] **Step 5.4: Commit**

```bash
git add src/data_inputs.py
git commit -m "docs(data_inputs): remove stale v2 references in docstrings"
```

---

## Task 6: Update `.claude/skills/learning-opportunities/resources/orientation.md`

**Files:**
- Modify: `.claude/skills/learning-opportunities/resources/orientation.md`

- [ ] **Step 6.1: Sweep the file for all v2 references**

Run Grep: `utils2|analysis2|_v2|preprocess_data_v2|_build_sector_means_v2` in `.claude/skills/learning-opportunities/resources/orientation.md` — note every hit.

- [ ] **Step 6.2: Apply the same substitution table from Task 4, Step 4.2**

Use the same pattern → replacement mapping. No Mermaid to worry about here.

- [ ] **Step 6.3: Verify the file is clean**

Run Grep: same pattern — expected: no hits.

- [ ] **Step 6.4: Commit**

```bash
git add .claude/skills/learning-opportunities/resources/orientation.md
git commit -m "docs(skills): update orientation.md for v2 removal"
```

---

## Task 7: Update `.posit/publish/deployments/deployment-MFAC.toml`

**Files:**
- Modify: `.posit/publish/deployments/deployment-MFAC.toml`

**Important state note (2026-04-08):** The prior chore commit `chore(posit): update
deploy metadata from 2026-04-02 redeploy` added `src/analysis2.py` and
`src/utils2.py` to this file's `files` list, but `src/analysis.py` and
`src/utils.py` were ALREADY present in the same list. Task 7 must therefore
**delete** the `src/analysis2.py` and `src/utils2.py` lines (and the benchmarking
target does not need to be added — `src/utils.py` is already listed, and after
the Task 1 rename the file manifest will need `src/benchmarking.py` instead of
`src/utils2.py`).

Corrected target end state for the `files` list: contains `src/analysis.py`,
`src/utils.py`, and `src/benchmarking.py`; does NOT contain `src/analysis2.py`
or `src/utils2.py`.

- [ ] **Step 7.1: Sweep the file**

Run Grep: `analysis2|utils2` in `.posit/publish/deployments/deployment-MFAC.toml`
— expected hits: `src/analysis2.py` and `src/utils2.py` in the `files` list.

- [ ] **Step 7.2: Delete `src/analysis2.py` line**

Remove the `'src/analysis2.py',` entry entirely from the `files` list. Do NOT
substitute — `src/analysis.py` is already present on a separate line.

- [ ] **Step 7.3: Replace `src/utils2.py` line with `src/benchmarking.py`**

Change `'src/utils2.py'` → `'src/benchmarking.py'`. (Unlike `analysis2.py`,
there is no existing `src/benchmarking.py` line to dedupe against.) Preserve
the surrounding formatting (quoting style, trailing comma or lack thereof —
match the existing lines).

- [ ] **Step 7.4: Verify**

Run Grep: `analysis2|utils2` in `.posit/publish/deployments/deployment-MFAC.toml`
— expected: no hits.

Run Grep: `src/benchmarking\.py` in the same file — expected: one hit inside
the `files` list.

Run Grep: `src/analysis\.py` in the same file — expected: at least one hit
(the pre-existing entry; do not expect a new duplicate).

- [ ] **Step 7.5: Commit**

```bash
git add .posit/publish/deployments/deployment-MFAC.toml
git commit -m "chore(posit): drop v2 module entries from deployment manifest

Removes src/analysis2.py (duplicate of already-present
src/analysis.py) and renames src/utils2.py to src/benchmarking.py
in the files list."
```

Note: `.posit/publish/cpf-api-LAHU.toml` was checked during pre-flight and
does NOT contain `analysis2`/`utils2` references — leave it untouched. If a
repo-wide sweep on the `.posit/` directory shows hits elsewhere, STOP and
surface before editing.

Run Grep (confirmation only): `analysis2|utils2` across `.posit/` — expected:
no remaining hits.

---

## Task 8: Update `manifest.json`

**Files:**
- Modify: `manifest.json`

- [ ] **Step 8.1: Sweep manifest.json**

Run Grep: `analysis2|utils2` in `manifest.json` — note every hit (expected around lines 292, 304, 310, 325, 340, 355, 364, 379 per the spec review).

- [ ] **Step 8.2: Apply substitutions to both `.py` and `.pyc` entries**

For both source-file keys and their `__pycache__/*.cpython-*.pyc` counterparts:
- `src/analysis2.py` → `src/analysis.py`
- `src/utils2.py` → `src/benchmarking.py`
- `tests/test_analysis2.py` → `tests/test_analysis.py`
- `tests/test_utils2.py` → `tests/test_benchmarking.py`
- Corresponding `__pycache__/analysis2.cpython-*.pyc` → `__pycache__/analysis.cpython-*.pyc` (same transformation for utils2, test_analysis2, test_utils2)

**Important:** `manifest.json` contains `checksum` values next to each file entry. The checksums will become stale once the underlying files are renamed. Do NOT attempt to recompute them by hand — they will be regenerated on the next `rsconnect deploy` run. Leave the checksum values as-is; only update the path strings.

- [ ] **Step 8.3: Verify JSON validity and cleanliness**

Run: `python -c "import json; json.load(open('manifest.json'))"` — expected: no output (valid JSON).
Run Grep: `analysis2|utils2` in `manifest.json` — expected: no hits.

- [ ] **Step 8.4: Commit**

```bash
git add manifest.json
git commit -m "chore(manifest): update file paths for v2 removal

Checksum values are left unchanged and will be regenerated on the
next rsconnect deploy."
```

---

## Task 9: Final verification

- [ ] **Step 9.1: Full test suite**

Run: `pytest`
Expected: all tests pass, same count as Step 0.2.

- [ ] **Step 9.2: Residual-reference sweep (spec verification command)**

Run Grep (across live files, excluding historical docs): pattern `utils2|analysis2|_v2|preprocess_data_v2|_build_sector_means_v2` with globs `*.py`, `*.md`, `*.toml`, `*.json` and NO path scope (i.e., repo root).

Expected hits — ALL of these are allowed and must be left untouched:
- `docs/v2-refactoring-spec.md` (historical)
- `docs/superpowers/plans/2026-03-27-v2-api-refactoring.md` (historical)
- `docs/superpowers/specs/2026-04-08-remove-v2-naming-design.md` (this refactor's own spec)
- `docs/superpowers/plans/2026-04-08-remove-v2-naming.md` (this plan)
- `.claude/settings.local.json` (machine-local, explicitly out of scope)
- Mermaid ids `PP2` / `BSM2` in `README.md` IF you chose to preserve them as Step 4.2 describes (they do not match the pattern anyway)
- Any file under `__pycache__/`
- Any `.html` file generated from the above

Anything else is a bug — investigate and fix before declaring the refactor complete.

- [ ] **Step 9.3: Show the commit log for the refactor**

Run: `git log --oneline <baseline-sha>..HEAD`
Expected: 8 commits, one per task (Tasks 1 through 8).

- [ ] **Step 9.4: Announce completion**

Surface the final status to the user: tests green, residual sweep clean, 8 commits on the branch. Do NOT push or open a PR automatically — that's a separate decision.
