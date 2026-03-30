# V2 API Refactoring Spec

## Motivation

The current `preprocess_data()` output mirrors the original Excel sheet layout (Tables, Bar Chart_Global, Data for Graphs). This made sense for initial parity validation, but the resulting API shape is cumbersome:

- The `tables` output only includes one benchmark group at a time (requires two calls for both).
- The `bar_chart` output uses the **country's** best year instead of the **global** best year — a bug, since the table ranks all countries and should maximise coverage.
- The `graphs` output bundles benchmarking score with percentile rank, but these serve different purposes and the percentile rank is already available in `bar_chart`.
- Output key names (`tables`, `bar_chart`, `graphs`) are tied to Excel sheet names rather than describing what the data represents.

The v2 refactoring rethinks the output shape from first principles to be simpler, more explicit, and self-contained.

## Architecture

Full file separation from v1 — old code remains completely untouched.

```
inputs/
  indicator_catalogue.csv   # NEW — indicator metadata as CSV (replaces
                            #        INDICATOR_CATALOGUE list in data_inputs.py)

src/
  data_inputs.py    # modified — loads catalogue from CSV, keeps derived dicts
                    #             for v1 backward compat, adds build_indicator_metadata()
  utils.py          # unchanged — pure formulas shared by v1 and v2
  utils2.py         # NEW — imports pure formulas from utils.py,
                    #        rewrites orchestration helpers
  analysis.py       # unchanged (v1)
  analysis2.py      # NEW — preprocess_data_v2()

main.py             # adds GET /v2/get_data alongside existing endpoints
```

### Dependency graph

```
data_inputs.py          (Layer 1 — catalogues, loaders)
       ↑
  utils.py              (Layer 2 — pure formulas)
       ↑
  utils2.py             (Layer 2b — simplified orchestration helpers,
       ↑                  imports pure formulas from utils.py)
       ↑
  analysis2.py          (Layer 3 — v2 orchestration)
       ↑
    main.py             (Layer 4 — HTTP endpoints)
```

## New output shape: `preprocess_data_v2()`

### Signature

```python
def preprocess_data_v2(
    data: pd.DataFrame,
    ref: pd.DataFrame,
    country_code: str,
    indicators: list[str],
    indicator_metadata: dict[str, dict],
    aggregation_exclusions: set[str],
) -> dict[str, pd.DataFrame]:
```

No `benchmark` parameter — both benchmark types are always computed.

**`indicator_metadata`**: A single lookup dict keyed by `short_name`, with each value containing `{"direction", "sector", "full_name", "sub_category"}`. Built from the indicator catalogue CSV via `build_indicator_metadata()` in `data_inputs.py` and passed through — avoids scattering multiple derived dicts (`INDICATOR_DIRECTION`, `INDICATOR_SECTOR`, etc.) across function signatures. All v2 functions that need indicator properties look them up from this one object.

Construction (in `data_inputs.py`):

```python
def build_indicator_metadata() -> dict[str, dict]:
    """Build the v2 indicator metadata dict from INDICATOR_CATALOGUE."""
    return {
        ind["short_name"]: {
            "direction": ind["direction"],
            "sector": ind["sector"],
            "full_name": ind["full_name"],
            "sub_category": ind["sub_category"],
        }
        for ind in INDICATOR_CATALOGUE
    }
```

At startup in `main.py`:

```python
_indicator_metadata = build_indicator_metadata()
```

### Return value

Dict with 4 keys:

---

#### `"values"` (replaces `"tables"`)

One row per indicator. Country value appears once; group means for both benchmark types are included as separate columns.

| Column | Type | Description |
|---|---|---|
| `sector` | str | Sector name |
| `indicator_short` | str | Short name |
| `indicator_full` | str | Full name |
| `direction` | str | `"higher_is_better"` or `"lower_is_better"` |
| `country_best_year` | int \| str | Country-specific best year (int or `">2010"`) |
| `country_value` | float \| None | Country's value at best year |
| `group_mean_income_group` | float \| None | Mean value for the country's income group |
| `group_mean_region` | float \| None | Mean value for the country's region |

**Year logic**: Uses `get_best_year_for_indicator()` (country-specific), same as current `tables`. When year is `">2010"`, both country value and group means are computed from per-country post-2010 averages.

**Note on year thresholds**: The coverage threshold (80 countries) and year cutoff (2010) used by `get_best_year_for_indicator()` are defined as module-level constants in `utils.py` (`MIN_COUNTRIES_FOR_LATEST` and `MIN_YEAR_CUTOFF`). These are the single source of truth — no hardcoding elsewhere.

---

#### `"percentile_rank"` (replaces `"bar_chart"`)

One row per indicator. Uses the **global** best year (fixing the v1 bug where country best year was used).

| Column | Type | Description |
|---|---|---|
| `sector` | str | Sector name |
| `indicator_short` | str | Short name |
| `indicator_full` | str | Full name |
| `direction` | str | `"higher_is_better"` or `"lower_is_better"` |
| `sub_category` | str \| None | Sub-category for sector aggregation |
| `global_best_year` | int | Global best year (year with max country coverage) |
| `country_pr` | float \| None | Country's directional percentile rank (0–1) |
| `mean_pr_HIC` | float \| None | Mean PR for High income group |
| `mean_pr_LMI` | float \| None | Mean PR for Lower middle income |
| `mean_pr_UMI` | float \| None | Mean PR for Upper middle income |
| `mean_pr_LIC` | float \| None | Mean PR for Low income |
| `mean_pr_{region_abbrev}` | float \| None | Mean PR for the country's region |

**Group mean PR logic**: For each group, compute the mean of raw indicator values across countries in that group, then rank that synthetic mean against the full global distribution using `directional_percentile_rank`. This matches the existing `group_mean_percentile()` logic.

**Coverage improvement over v1**: Because `get_global_best_year()` always returns an int (or None), indicators where the *country's* best year had low coverage (triggering `">2010"` in v1) will now get a row — the global best year maximises coverage by definition. This means v2 `percentile_rank` may include more indicators than v1 `bar_chart` for the same country.

**Dynamic column set**: The 4 income group columns (`mean_pr_HIC`, `mean_pr_LMI`, `mean_pr_UMI`, `mean_pr_LIC`) are always present. The region column (`mean_pr_{region_abbrev}`) varies by country — only the focal country's region is included. This matches v1 behavior.

---

#### `"percentile_rank_sector_mean"` (replaces `"bar_chart_sector_means"`)

Same computation as v1: sub-category-weighted sector-level means of the PR columns, scaled to 0–100. Just renamed for clarity.

---

#### `"distance"` (replaces `"graphs"`)

Long format — one row per (indicator, benchmark_type). Only contains benchmarking score (percentile rank removed — it's already in `percentile_rank`).

| Column | Type | Description |
|---|---|---|
| `sector` | str | Sector name |
| `indicator_short` | str | Short name |
| `indicator_full` | str | Full name |
| `direction` | str | `"higher_is_better"` or `"lower_is_better"` |
| `sub_category` | str \| None | Sub-category |
| `benchmark_type` | str | `"income_group"` or `"region"` |
| `benchmark_score` | float \| None | Benchmarking score (0–1) |

**Year logic**: Uses `get_best_year_for_indicator()` (country-specific), same as current `graphs`. When year is `">2010"`, uses per-country post-2010 averages for both country and pool.

---

## `utils2.py` — simplified orchestration helpers

Imports all pure formulas from `utils.py` (no duplication):

```python
from src.utils import (
    MIN_YEAR_CUTOFF, YEAR_SENTINEL,
    percentile_rank_inc, directional_percentile_rank,
    benchmarking_score, compute_world_worst_corrected,
    get_best_year_for_indicator, get_global_best_year,
    get_country_value, get_country_classification,
    group_mean_percentile,
)
```

### New / rewritten functions

#### `resolve_country_window(data, country_code, indicator, country_year)`

Moved from `analysis.py`'s `_resolve_country_window` and made public. Same logic:

- When `country_year` is an int: filter to that year, group by country, mean value.
- When `country_year` is `">2010"`: filter to years > 2010, group by country, mean value.
- When `country_year` is None: return `(None, empty DataFrame)`.

Returns `(country_value, pool_df)` where `pool_df` has columns: `country_code, value, region, income_group`.

#### `build_global_percentile_rank_table(data, global_best_years, indicator_metadata)`

Thin wrapper around `build_percentile_rank_table` from `utils.py`. Pre-filters `global_best_years` to remove `None` entries and extracts a flat `{indicator: direction}` dict from `indicator_metadata` to match the existing function's signature.

The existing `build_percentile_rank_table` already skips `YEAR_SENTINEL` and `None` years, so this wrapper is mainly a convenience for translating the v2 `indicator_metadata` format.

Returns DataFrame with columns: `country_code, indicator_short, year, value, percentile_rank`.

#### `compute_all_group_mean_percentiles(all_values, group_labels_df, direction, region, region_abbrev)`

Computes mean PRs for all 4 income groups + the country's region in a single call.

For each group:
1. Compute mean of raw indicator values for countries in that group.
2. Rank that mean against `all_values` using `directional_percentile_rank`.

Parameters:
- `all_values`: Series of raw indicator values for all countries (used as the global distribution for ranking).
- `group_labels_df`: DataFrame with columns `income_group, region` indexed by country, used to identify group membership.
- `direction`: indicator direction string.
- `region`: full region name of the focal country.
- `region_abbrev`: abbreviated region name for column naming.

Returns: `dict[str, float | None]` — e.g. `{"mean_pr_HIC": 0.45, "mean_pr_LIC": 0.32, ..., "mean_pr_EAP": 0.58}`.

#### `compute_benchmark_score(pool_df, country_val, bench_col, bench_label, direction)`

Extracts benchmarking score computation from the current `_build_graphs_row`. Given a pool of country values and a benchmark group, computes:

1. Benchmark best (min or max of group values depending on direction).
2. World worst (max or min of all values depending on direction).
3. World worst corrected via `compute_world_worst_corrected`.
4. Final score via `benchmarking_score`.

Returns: `float | np.nan` — returns `np.nan` when inputs are missing or score is undefined. Follows the codebase convention: utils-layer functions return `np.nan` for undefined results; `_serialize()` in `main.py` converts to `None` for JSON output.

---

## `analysis2.py` — orchestration flow

Imports from `data_inputs.py`: `INCOME_GROUP_ABBREV`, `REGION_FULL_TO_ABBREV` (for resolving abbreviations and benchmark labels).

### `preprocess_data_v2()` internal steps

#### Step 1: Classification

Look up country's `region`, `income_group`, and `region_abbrev` (via `REGION_FULL_TO_ABBREV`) from `ref`.

#### Step 2: Build `values`

For each indicator:
1. `get_best_year_for_indicator(data, indicator, country_code)` → `best_year`
2. `resolve_country_window(data, country_code, indicator, best_year)` → `(country_val, pool_df)`
3. Compute `group_mean_income_group` = mean of `pool_df` values where `income_group` matches country's income group
4. Compute `group_mean_region` = mean of `pool_df` values where `region` matches country's region
5. Emit one row

#### Step 3: Build `percentile_rank`

First, compute global best years for all indicators and build the PR table in one pass:
1. `{ind: get_global_best_year(data, ind) for ind in indicators}` → `global_best_years`
2. `build_global_percentile_rank_table(data, global_best_years, indicator_metadata)` → full PR table

Then, for each indicator:
1. Skip if `global_best_year` is `None` (no data for this indicator).
2. Extract country's PR from the PR table.
3. Join PR table slice with group labels (`income_group`, `region`) from the raw data.
4. `compute_all_group_mean_percentiles(all_values, group_labels_df, direction, region, region_abbrev)` → dict of mean PRs.
5. Look up `direction`, `sub_category` from `indicator_metadata`.
6. Emit one row with all columns.

#### Step 4: Build `percentile_rank_sector_mean`

Aggregate `percentile_rank` rows by sector using sub-category weighting (same logic as v1's `_build_sector_means`). Sub-categories are looked up from `indicator_metadata` (not from the global `INDICATOR_SUBCATEGORY` dict). Scale to 0–100.

#### Step 5: Build `distance`

For each indicator, for each `benchmark_type` in `["income_group", "region"]`:
1. Reuse `(country_val, pool_df)` from Step 2 (same year logic).
2. Resolve benchmark parameters from country classification:
   - `benchmark_type == "income_group"` → `bench_col = "income_group"`, `bench_label = country's income group`
   - `benchmark_type == "region"` → `bench_col = "region"`, `bench_label = country's region`
3. `compute_benchmark_score(pool_df, country_val, bench_col, bench_label, direction)` → score.
4. Look up `direction`, `sub_category` from `indicator_metadata`.
5. Emit one row with `benchmark_type` and `benchmark_score`.

---

## New endpoint in `main.py`

```
GET /v2/get_data?country=<ISO3>
```

- No `benchmark` parameter (both types always included in response)
- Calls `preprocess_data_v2()` with the module-level `_data`, `_ref`, `_indicators`, `_indicator_metadata`, `_aggregation_exclusions`
- Serializes response through existing `_serialize()` helper
- Same error handling pattern as v1 endpoint

Existing endpoints (`GET /get_data`, `GET /indicators`, `GET /regions`) remain unchanged.

---

## Indicator catalogue as CSV

The hardcoded `INDICATOR_CATALOGUE` list in `data_inputs.py` is moved to a CSV file at `inputs/indicator_catalogue.csv` for easier maintenance.

**CSV columns**: `short_name, full_name, sector, direction, sub_category`

**Changes to `data_inputs.py`**:
- Add `load_indicator_catalogue(filepath)` → returns the list-of-dicts format currently used by `INDICATOR_CATALOGUE`.
- `INDICATOR_CATALOGUE` is still populated at module level (by calling the loader with a default path) so v1 code and all derived dicts (`INDICATOR_DIRECTION`, `INDICATOR_SECTOR`, etc.) continue to work unchanged.
- Add `build_indicator_metadata()` → returns the `{short_name: {direction, sector, full_name, sub_category}}` dict used by v2.

This change is backward-compatible: v1 code sees no difference, v2 code uses the new `build_indicator_metadata()` helper.

**Note**: The CSV file lives in `inputs/` (gitignored alongside the Excel file). It should be committed to the repo since it is a static configuration file, not sensitive data. Add an exception in `.gitignore` if needed.

---

## Bug fix included

**v1 bug**: `bar_chart` uses `country_best_years` (from `get_best_year_for_indicator`) to build the PR table, but labels the column `global_best_year`. Since this table ranks all countries across all groups, it should use `get_global_best_year()` to maximise data coverage.

**v2 fix**: `percentile_rank` uses `get_global_best_year()` correctly. The column name `global_best_year` now accurately reflects the data.

---

## Migration path

1. Implement `utils2.py`, `analysis2.py`, and the v2 endpoint.
2. Write tests for all new functions (following CLAUDE.md test patterns).
3. Validate v2 output against Excel reference values.
4. Deploy v2 endpoint alongside v1. Allow multiple users to manually test the new endpoint and collect feedback before proceeding.
5. Once user testing is complete and no issues are found, deprecate v1 endpoint and eventually remove `analysis.py` + old endpoint.
6. At that point, `utils2.py` can be renamed back to `utils.py` (or its functions merged in).
