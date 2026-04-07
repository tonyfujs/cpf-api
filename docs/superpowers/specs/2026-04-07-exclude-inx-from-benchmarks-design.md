# Exclude INX from benchmark computations and outputs

**Date:** 2026-04-07
**Status:** Draft

## Background

The country reference table loaded from `inputs/reference/fmr-income-groups.json`
includes an `INX` ("Not classified") income group. INX exists so that countries
like Ethiopia (`ETH`) and Venezuela (`VEN`) — which the World Bank does not
currently classify into HIC/UMC/LMC/LIC — still appear in the `ref` DataFrame
and remain valid focal countries for analysis.

INX is a valid classification for a focal country, but it is **not** a meaningful
peer group:

- The set of unclassified countries is small and arbitrary, so averaging over it
  produces noisy figures with no economic interpretation.
- Reporting an `INX` mean alongside HIC/UMC/LMC/LIC implies INX is a comparable
  income tier, which it is not.
- Computing a benchmark score against the INX peer set for an INX focal country
  is even less meaningful — the country is being benchmarked against itself plus
  a handful of other unclassified countries.

This spec excludes INX from peer-group aggregations across both the v1
(`preprocess_data`) and v2 (`preprocess_data_v2`) analysis pipelines, while
keeping INX countries in `ref` and as valid focal countries.

## Principles

Two rules drive every change in this spec:

- **Rule A — INX is never a peer-group column.** No `mean_pr_INX` field appears
  in any output of either pipeline.
- **Rule B — When the focal country's income group is INX, no income-group
  aggregate is computed for that country.** Affected fields are emitted as
  `None` so the output schema stays uniform across countries.

Region-based aggregations are unaffected: an INX focal country is still
benchmarked against its WB region as normal.

## Scope

In scope:

- v1 `preprocess_data` outputs `bar_chart` and `bar_chart_sector_means` (Rule A
  only).
- v2 `preprocess_data_v2` outputs `percentile_rank`,
  `percentile_rank_sector_mean`, `values`, and `distance` (Rules A and B).
- Shared helper `compute_all_group_mean_percentiles` in `src/utils2.py`.
- A single named constant `UNCLASSIFIED_INCOME_GROUP_CODE = "INX"` in
  `src/data_inputs.py`, imported wherever the rule is applied.
- Test updates in `tests/test_utils2.py` and new coverage in
  `tests/test_analysis.py` and `tests/test_analysis2.py`.

Out of scope (explicitly parked):

- v1 `/get_data?country=<INX_country>&benchmark=income_group` behavior. The v1
  endpoint is being removed; how `tables.group_mean_value` and
  `graphs.benchmarking_score` should look for an INX focal country in v1 will
  be decided when v1 is retired. They stay as-is for now.
- Filtering INX countries out of `ref`. They must remain.
- Any change to the shape of the `ref` DataFrame returned by
  `load_country_reference()`.

## Detailed changes

### 1. Named constant

Add to `src/data_inputs.py`, near the income-group derivation block (after
`INCOME_GROUP_ABBREV` is built):

```python
UNCLASSIFIED_INCOME_GROUP_CODE = "INX"
```

This is the single source of truth for the unclassified-income-group code.
`src/analysis.py`, `src/analysis2.py`, and `src/utils2.py` import it instead of
hardcoding the string `"INX"`.

### 2. `compute_all_group_mean_percentiles` (Rule A)

File: `src/utils2.py`

In the loop over `INCOME_GROUP_ABBREV` inside `compute_all_group_mean_percentiles`,
skip the unclassified group so the returned dict no longer contains
`mean_pr_INX`:

```python
for abbrev, label in INCOME_GROUP_ABBREV.items():
    if abbrev == UNCLASSIFIED_INCOME_GROUP_CODE:
        continue
    mean_pr = group_mean_percentile(...)
    result[f"mean_pr_{abbrev}"] = mean_pr
```

Effect: every consumer of this function (currently
`preprocess_data_v2._build_pr_rows`) automatically loses the `mean_pr_INX` key.

### 3. v2 `_build_sector_means_v2` (Rule A)

File: `src/analysis2.py`

Remove `"mean_pr_INX"` from the hardcoded `pr_cols` list:

```python
pr_cols = [
    "mean_pr_HIC", "mean_pr_LMC", "mean_pr_UMC",
    "mean_pr_LIC", f"mean_pr_{region_abbrev}", "country_pr",
]
```

Effect: `percentile_rank_sector_mean` rows no longer contain a `mean_pr_INX`
column.

### 4. v1 `_build_bar_chart_row` (Rule A)

File: `src/analysis.py`

Same skip pattern as #2:

```python
for abbrev, label in INCOME_GROUP_ABBREV.items():
    if abbrev == UNCLASSIFIED_INCOME_GROUP_CODE:
        continue
    ...
```

Effect: `bar_chart` rows no longer contain a `mean_pr_INX` column.

### 5. v1 `_build_sector_means` (Rule A)

File: `src/analysis.py`

Remove `"mean_pr_INX"` from the hardcoded `bar_pr_cols` list (mirror of #3).

Effect: `bar_chart_sector_means` rows no longer contain a `mean_pr_INX` column.

### 6. v2 `values.group_mean_income_group` (Rule B)

File: `src/analysis2.py`, in the per-indicator loop that builds `values_rows`.

When the focal country's income group code is INX, force
`group_mean_income_group` to `None` regardless of pool contents:

```python
if income_group_abbrev == UNCLASSIFIED_INCOME_GROUP_CODE:
    group_mean_ig = None
else:
    if not pool_df.empty:
        ig_vals = pool_df.loc[pool_df["income_group"] == income_group, "value"].dropna()
        group_mean_ig = round(float(ig_vals.mean()), 6) if not ig_vals.empty else None
    else:
        group_mean_ig = None
```

The `income_group_abbrev` is already resolved earlier in `preprocess_data_v2`
(via `INCOME_GROUP_FULL_TO_ABBREV.get(income_group, "IG")`), so the check is
free.

Effect: for an INX focal country, every row of `values` has
`group_mean_income_group = None`. `group_mean_region` is unchanged.

### 7. v2 `distance` table (Rule B, Option A semantics)

File: `src/analysis2.py`, in the per-indicator loop that builds `distance_rows`.

The loop currently always emits two rows per indicator: one with
`benchmark_type="income_group"` and one with `benchmark_type="region"`. We keep
that schema (uniform across countries) but special-case the income-group row
for INX focal countries:

```python
for bench_type in ["income_group", "region"]:
    if bench_type == "income_group":
        if income_group_abbrev == UNCLASSIFIED_INCOME_GROUP_CODE:
            score = None
        else:
            score = compute_benchmark_score(
                pool_df, country_val, "income_group", income_group, meta["direction"],
            )
    else:
        score = compute_benchmark_score(
            pool_df, country_val, "region", region, meta["direction"],
        )
    distance_rows.append({..., "benchmark_type": bench_type, "benchmark_score": score})
```

Note: `compute_benchmark_score` currently returns `np.nan` on missing inputs.
For the INX case we explicitly use Python `None` so the override is unambiguous
when reading the table — and `_serialize` in `main.py` already converts both
`np.nan` and `None` to JSON `null`, so consumers see the same thing.

Effect: for an INX focal country, every indicator's `distance` rows still
include both `benchmark_type` values; the `income_group` row has
`benchmark_score=None`.

### 8. Docstring updates

- `src/analysis.py` module docstring (lines 25, 31): drop `INX` / `mean_pr_INX`
  from the column listings.
- `src/analysis2.py` `_build_sector_means_v2` docstring: no functional change
  but the comment listing the columns should match the new code.
- `src/utils2.py` `compute_all_group_mean_percentiles` docstring: note that the
  unclassified income group is excluded.

### 9. Tests

#### 9a. Updates to existing tests

`tests/test_utils2.py::TestComputeAllGroupMeanPercentiles`:

- `test_returns_dict_with_expected_keys`: drop `"mean_pr_INX"` from
  `expected_keys`.
- `test_missing_group_returns_none`: remove the `INX` mention in the comment;
  the assertion block already only checks UMC and LMC.

#### 9b. New tests

`tests/test_utils2.py`:

- `test_inx_excluded_when_present_in_data` — fixture with at least one INX
  country in `group_labels_df["income_group"]`. Assert `"mean_pr_INX"` is not
  in the result keys, and the other groups still compute correctly.

`tests/test_analysis2.py`:

- `test_inx_focal_country_distance_income_group_is_none` — INX focal country.
  Assert every `benchmark_type=="income_group"` row in `distance` has
  `benchmark_score is None`. Assert `region` rows are unaffected.
- `test_inx_focal_country_values_group_mean_income_group_is_none` — same focal
  country. Assert every row in `values` has `group_mean_income_group is None`
  and `group_mean_region` is populated where data allows.
- `test_percentile_rank_has_no_inx_column` — non-INX focal country with INX
  countries in the pool. Assert `"mean_pr_INX"` is not in
  `percentile_rank.columns` or `percentile_rank_sector_mean.columns`.

`tests/test_analysis.py`:

- `test_bar_chart_has_no_inx_column` — equivalent assertion for the v1 path:
  `"mean_pr_INX"` not in `bar_chart.columns` or
  `bar_chart_sector_means.columns`.

#### 9c. Fixture updates

`tests/conftest.py`: review whether existing fixtures already include an INX
country. If not, add one (e.g., a country `XYZ` with `income_group="Not
classified"` in both `sample_data` and `sample_ref`). Keep fixture size minimal
— one INX country is enough to exercise both rules.

Reference values to verify against the fixture:

- For an INX focal country with the new fixture, `values.group_mean_income_group`
  must be `None` for every indicator, and `distance` rows where
  `benchmark_type=="income_group"` must have `benchmark_score is None`.
- For a non-INX focal country, none of the column assertions about
  `mean_pr_INX` should fire.

## Migration and compatibility

- **API consumers** that expected a `mean_pr_INX` field in any of the affected
  outputs will see it disappear. Documented as a breaking change in the next
  release notes. The v2 endpoint is currently the forward path, so consumers
  should be migrated there anyway.
- **JSON serialization** is unaffected — `_serialize` in `main.py` already
  converts `None` and `np.nan` to JSON `null`.
- **No data file changes.** `inputs/reference/fmr-income-groups.json` still
  contains INX, and `INCOME_GROUP_ABBREV` still includes it (so callers that
  legitimately need the constant can still see it).

## Risks

- **Forgotten INX references in derived constants.** `VALID_INCOME_GROUPS`
  still contains the unclassified label. Validating user input against that
  list would still accept INX as a benchmark target — but the v1 endpoint is
  being removed and the v2 endpoint takes no benchmark parameter, so this is
  not exercised today. Left as-is.
- **Tests that hardcode column counts** (e.g., `assert len(df.columns) == N`)
  may break. Quick scan of `tests/test_analysis*.py` shows assertions are
  column-name based, not count-based, so this risk is low. Verify during
  implementation.
