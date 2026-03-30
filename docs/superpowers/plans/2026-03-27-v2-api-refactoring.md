# V2 API Refactoring Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Implement the v2 API output shape (values, percentile_rank, percentile_rank_sector_mean, distance) with simplified orchestration helpers, alongside the existing v1 endpoint.

**Architecture:** Full file separation from v1. New files `src/utils2.py` and `src/analysis2.py` import pure formulas from `utils.py` but rewrite orchestration helpers. The indicator catalogue moves from a hardcoded list to a CSV file. A new `GET /v2/get_data` endpoint serves the v2 output. Old code is untouched.

**Tech Stack:** Python 3.11+, pandas, numpy, FastAPI, pytest

**Spec:** `docs/v2-refactoring-spec.md`

---

## File Map

| Action | File | Responsibility |
|---|---|---|
| Create | `inputs/indicator_catalogue.csv` | Indicator metadata as CSV (37 rows) |
| Modify | `src/data_inputs.py` | Add `load_indicator_catalogue()` and `build_indicator_metadata()` |
| Modify | `.gitignore` | Add exception for `indicator_catalogue.csv` |
| Create | `src/utils2.py` | Orchestration helpers: `resolve_country_window`, `build_global_percentile_rank_table`, `compute_all_group_mean_percentiles`, `compute_benchmark_score` |
| Create | `src/analysis2.py` | `preprocess_data_v2()` orchestration |
| Modify | `main.py` | Add `GET /v2/get_data` endpoint, `_indicator_metadata` startup var |
| Create | `tests/test_utils2.py` | Tests for utils2 helpers |
| Create | `tests/test_analysis2.py` | Tests for v2 orchestration |
| Modify | `tests/test_main.py` | Tests for v2 endpoint |
| Modify | `tests/test_data_inputs.py` | Tests for CSV loader and `build_indicator_metadata()` |
| Modify | `tests/conftest.py` | Add `indicator_metadata` fixture |

---

## Task 1: Indicator catalogue CSV and loaders

**Files:**
- Create: `inputs/indicator_catalogue.csv`
- Modify: `src/data_inputs.py`
- Modify: `.gitignore`
- Modify: `tests/test_data_inputs.py`

### Step 1.1: Write test for `load_indicator_catalogue`

- [ ] Add tests to `tests/test_data_inputs.py`:

```python
class TestLoadIndicatorCatalogue:

    def test_loads_csv_and_returns_list_of_dicts(self, tmp_path):
        csv = tmp_path / "catalogue.csv"
        csv.write_text(
            "short_name,full_name,sector,direction,sub_category\n"
            "ind_a,Full A,Env,higher_is_better,\n"
            "ind_b,Full B,Water,lower_is_better,Blue\n"
        )
        result = load_indicator_catalogue(csv)
        assert len(result) == 2
        assert result[0]["short_name"] == "ind_a"
        assert result[0]["direction"] == "higher_is_better"
        assert result[0]["sub_category"] is None  # empty → None
        assert result[1]["sub_category"] == "Blue"

    def test_preserves_all_fields(self, tmp_path):
        csv = tmp_path / "catalogue.csv"
        csv.write_text(
            "short_name,full_name,sector,direction,sub_category\n"
            "cereal_yield,Cereal yield (kg per hectare),Agriculture,higher_is_better,Production\n"
        )
        result = load_indicator_catalogue(csv)
        row = result[0]
        assert set(row.keys()) == {"short_name", "full_name", "sector", "direction", "sub_category"}
```

- [ ] Run test to verify it fails:

```bash
pytest tests/test_data_inputs.py::TestLoadIndicatorCatalogue -v
```

Expected: FAIL — `load_indicator_catalogue` not defined.

### Step 1.2: Write test for `build_indicator_metadata`

- [ ] Add test to `tests/test_data_inputs.py`:

```python
class TestBuildIndicatorMetadata:

    def test_returns_dict_keyed_by_short_name(self):
        result = build_indicator_metadata()
        assert isinstance(result, dict)
        assert "cereal_yield" in result
        assert set(result["cereal_yield"].keys()) == {"direction", "sector", "full_name", "sub_category"}

    def test_consistent_with_catalogue(self):
        meta = build_indicator_metadata()
        assert len(meta) == len(INDICATOR_CATALOGUE)
        for ind in INDICATOR_CATALOGUE:
            assert meta[ind["short_name"]]["direction"] == ind["direction"]
```

- [ ] Run test to verify it fails:

```bash
pytest tests/test_data_inputs.py::TestBuildIndicatorMetadata -v
```

Expected: FAIL — `build_indicator_metadata` not defined.

### Step 1.3: Create CSV file and implement loaders

- [ ] Create `inputs/indicator_catalogue.csv` from the existing `INDICATOR_CATALOGUE` list. Export all 36 indicator rows (plus 1 header row) with columns: `short_name,full_name,sector,direction,sub_category`. Empty `sub_category` values should be empty strings (the loader converts them to `None`).

- [ ] Add `.gitignore` exception. Change the first line from `/inputs/*` to:

```
/inputs/*
!/inputs/indicator_catalogue.csv
```

- [ ] Add to `src/data_inputs.py` (after the existing imports, before `INDICATOR_CATALOGUE`):

```python
import csv

CATALOGUE_PATH = Path(__file__).parent.parent / "inputs" / "indicator_catalogue.csv"


def load_indicator_catalogue(filepath: str | Path = CATALOGUE_PATH) -> list[dict]:
    """
    Load indicator catalogue from a CSV file.

    Returns a list of dicts with keys:
        short_name, full_name, sector, direction, sub_category
    Empty sub_category values are converted to None.
    """
    records = []
    with open(filepath, newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            if not row["sub_category"]:
                row["sub_category"] = None
            records.append(dict(row))
    return records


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

- [ ] Replace the hardcoded `INDICATOR_CATALOGUE = [...]` list with:

```python
INDICATOR_CATALOGUE = load_indicator_catalogue()
```

Keep all the derived dicts (`INDICATOR_DIRECTION`, `INDICATOR_SECTOR`, etc.) unchanged — they still build from `INDICATOR_CATALOGUE`.

### Step 1.4: Run tests

- [ ] Run all tests to verify CSV loader works and nothing is broken:

```bash
pytest tests/test_data_inputs.py -v
```

Expected: ALL PASS.

- [ ] Run full test suite to verify backward compatibility:

```bash
pytest -v
```

Expected: ALL PASS — v1 code sees no difference.

### Step 1.5: Commit

- [ ] Commit:

```bash
git add inputs/indicator_catalogue.csv src/data_inputs.py .gitignore tests/test_data_inputs.py
git commit -m "refactor: move indicator catalogue to CSV, add build_indicator_metadata()"
```

---

## Task 2: `indicator_metadata` fixture in conftest

**Files:**
- Modify: `tests/conftest.py`

### Step 2.1: Add fixture

- [ ] Add to `tests/conftest.py`:

```python
@pytest.fixture
def indicator_metadata():
    """
    Indicator metadata dict for the two test indicators.
    Matches the structure returned by build_indicator_metadata().
    """
    return {
        "cereal_yield": {
            "direction": "higher_is_better",
            "sector": "Agriculture",
            "full_name": "Cereal yield (kg per hectare)",
            "sub_category": "Production",
        },
        "water_stress_withdrawal_ratio": {
            "direction": "lower_is_better",
            "sector": "Water",
            "full_name": "Level of water stress: freshwater withdrawal as a proportion of available freshwater resources",
            "sub_category": "Water resources",
        },
    }
```

### Step 2.2: Commit

- [ ] Commit:

```bash
git add tests/conftest.py
git commit -m "test: add indicator_metadata fixture for v2 tests"
```

---

## Task 3: `resolve_country_window` in utils2

**Files:**
- Create: `src/utils2.py`
- Create: `tests/test_utils2.py`

### Step 3.1: Write failing tests

- [ ] Create `tests/test_utils2.py`:

```python
"""
Unit tests for src/utils2.py — v2 orchestration helpers.
"""

import numpy as np
import pandas as pd
import pytest

from src.utils import YEAR_SENTINEL
from src.utils2 import resolve_country_window


class TestResolveCountryWindow:

    def test_year_none_returns_none_and_empty(self, sample_data):
        val, pool = resolve_country_window(sample_data, "AAA", "cereal_yield", None)
        assert val is None
        assert pool.empty

    def test_single_year_returns_value_and_pool(self, sample_data):
        val, pool = resolve_country_window(sample_data, "AAA", "cereal_yield", 2018)
        assert val == pytest.approx(10.0)
        assert set(pool.columns) == {"country_code", "value", "region", "income_group"}
        assert len(pool) == 3  # AAA, BBB, CCC

    def test_missing_country_returns_none_value(self, sample_data):
        val, pool = resolve_country_window(sample_data, "ZZZ", "cereal_yield", 2018)
        assert val is None
        assert len(pool) == 3  # pool still has data

    def test_post2010_averaging(self, sample_data):
        """'>2010' averages all post-2010 observations per country."""
        val, pool = resolve_country_window(
            sample_data, "AAA", "cereal_yield", YEAR_SENTINEL
        )
        # AAA: 2018→10.0, 2015→8.0 → mean = 9.0
        assert val == pytest.approx(9.0)
        assert set(pool["country_code"]) == {"AAA", "BBB", "CCC"}

    def test_pool_has_group_labels(self, sample_data):
        _, pool = resolve_country_window(sample_data, "AAA", "cereal_yield", 2018)
        assert "region" in pool.columns
        assert "income_group" in pool.columns
```

- [ ] Run to verify failure:

```bash
pytest tests/test_utils2.py::TestResolveCountryWindow -v
```

Expected: FAIL — `src.utils2` does not exist.

### Step 3.2: Implement `resolve_country_window`

- [ ] Create `src/utils2.py`:

```python
"""
utils2.py
=========
Layer 2b – Simplified orchestration helpers for v2 API.

Imports pure formulas from utils.py. Adds higher-level helpers
that combine multiple pure functions for v2 analysis workflows.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from src.utils import (
    MIN_YEAR_CUTOFF,
    YEAR_SENTINEL,
    benchmarking_score,
    build_percentile_rank_table,
    compute_world_worst_corrected,
    directional_percentile_rank,
    get_best_year_for_indicator,
    get_country_classification,
    get_country_value,
    get_global_best_year,
    group_mean_percentile,
    percentile_rank_inc,
)


def resolve_country_window(
    data: pd.DataFrame,
    country_code: str,
    indicator: str,
    country_year: int | str | None,
) -> tuple[float | None, pd.DataFrame]:
    """
    Return (country_value, pool_df) for the given indicator and year.

    When country_year == YEAR_SENTINEL, both the country value and pool
    are built from per-country post-2010 averages (matching Excel logic).
    Otherwise a single-year slice is used.

    pool_df has columns: country_code, value, region, income_group.
    """
    if country_year is None:
        return None, pd.DataFrame()

    if country_year == YEAR_SENTINEL:
        mask = (
            (data["indicator_short"] == indicator)
            & (data["year"] > MIN_YEAR_CUTOFF)
        )
    else:
        mask = (
            (data["indicator_short"] == indicator)
            & (data["year"] == country_year)
        )

    pool_df = (
        data[mask]
        .groupby("country_code")
        .agg(
            value=("value", "mean"),
            region=("region", "first"),
            income_group=("income_group", "first"),
        )
        .reset_index()
        .dropna(subset=["value"])
    )
    country_rows = pool_df[pool_df["country_code"] == country_code]["value"]
    country_val = float(country_rows.iloc[0]) if not country_rows.empty else None
    return country_val, pool_df
```

### Step 3.3: Run tests

- [ ] Run:

```bash
pytest tests/test_utils2.py::TestResolveCountryWindow -v
```

Expected: ALL PASS.

### Step 3.4: Commit

- [ ] Commit:

```bash
git add src/utils2.py tests/test_utils2.py
git commit -m "feat: add resolve_country_window to utils2.py"
```

---

## Task 4: `build_global_percentile_rank_table` in utils2

**Files:**
- Modify: `src/utils2.py`
- Modify: `tests/test_utils2.py`

### Step 4.1: Write failing tests

- [ ] Add to `tests/test_utils2.py`:

```python
from src.utils2 import build_global_percentile_rank_table


class TestBuildGlobalPercentileRankTable:

    def test_output_columns(self, sample_data, indicator_metadata):
        years = {"cereal_yield": 2018}
        result = build_global_percentile_rank_table(sample_data, years, indicator_metadata)
        assert set(result.columns) == {
            "country_code", "indicator_short", "year", "value", "percentile_rank",
        }

    def test_none_year_skipped(self, sample_data, indicator_metadata):
        years = {"cereal_yield": None}
        result = build_global_percentile_rank_table(sample_data, years, indicator_metadata)
        assert result.empty

    def test_ranks_match_utils(self, sample_data, indicator_metadata):
        """Output should match build_percentile_rank_table for the same inputs."""
        years = {"cereal_yield": 2018}
        result = build_global_percentile_rank_table(sample_data, years, indicator_metadata)
        pr = result.set_index("country_code")["percentile_rank"]
        # Values [10, 20, 30], higher_is_better: AAA=0.0, BBB=0.5, CCC=1.0
        assert pr["AAA"] == pytest.approx(0.0)
        assert pr["BBB"] == pytest.approx(0.5)
        assert pr["CCC"] == pytest.approx(1.0)

    def test_multiple_indicators(self, sample_data, indicator_metadata):
        years = {"cereal_yield": 2018, "water_stress_withdrawal_ratio": 2019}
        result = build_global_percentile_rank_table(sample_data, years, indicator_metadata)
        assert set(result["indicator_short"].unique()) == {
            "cereal_yield", "water_stress_withdrawal_ratio",
        }
```

- [ ] Run to verify failure:

```bash
pytest tests/test_utils2.py::TestBuildGlobalPercentileRankTable -v
```

Expected: FAIL — `build_global_percentile_rank_table` not defined.

### Step 4.2: Implement

- [ ] Add to `src/utils2.py`:

```python
def build_global_percentile_rank_table(
    data: pd.DataFrame,
    global_best_years: dict[str, int | None],
    indicator_metadata: dict[str, dict],
) -> pd.DataFrame:
    """
    Thin wrapper around build_percentile_rank_table for v2.

    Filters out None years and extracts a flat direction dict
    from indicator_metadata to match the existing function signature.
    """
    filtered_years = {
        ind: year for ind, year in global_best_years.items()
        if year is not None
    }
    directions = {
        ind: indicator_metadata[ind]["direction"]
        for ind in filtered_years
        if ind in indicator_metadata
    }
    return build_percentile_rank_table(data, filtered_years, directions)
```

### Step 4.3: Run tests

- [ ] Run:

```bash
pytest tests/test_utils2.py::TestBuildGlobalPercentileRankTable -v
```

Expected: ALL PASS.

### Step 4.4: Commit

- [ ] Commit:

```bash
git add src/utils2.py tests/test_utils2.py
git commit -m "feat: add build_global_percentile_rank_table to utils2.py"
```

---

## Task 5: `compute_all_group_mean_percentiles` in utils2

**Files:**
- Modify: `src/utils2.py`
- Modify: `tests/test_utils2.py`

### Step 5.1: Write failing tests

- [ ] Add to `tests/test_utils2.py`:

```python
from src.utils2 import compute_all_group_mean_percentiles


class TestComputeAllGroupMeanPercentiles:

    def test_returns_dict_with_expected_keys(self):
        all_values = pd.Series([10.0, 20.0, 30.0, 40.0])
        group_labels = pd.DataFrame({
            "income_group": ["High income", "Low income", "High income", "Low income"],
            "region": ["Region1", "Region1", "Region2", "Region2"],
        })
        result = compute_all_group_mean_percentiles(
            all_values, group_labels, "higher_is_better", "Region1", "R1"
        )
        assert "mean_pr_HIC" in result
        assert "mean_pr_LIC" in result
        assert "mean_pr_LMI" in result
        assert "mean_pr_UMI" in result
        assert "mean_pr_R1" in result

    def test_missing_group_returns_none(self):
        """No 'Upper middle income' countries → mean_pr_UMI is None."""
        all_values = pd.Series([10.0, 20.0])
        group_labels = pd.DataFrame({
            "income_group": ["High income", "Low income"],
            "region": ["Region1", "Region1"],
        })
        result = compute_all_group_mean_percentiles(
            all_values, group_labels, "higher_is_better", "Region1", "R1"
        )
        assert result["mean_pr_UMI"] is None
        assert result["mean_pr_LMI"] is None

    def test_higher_is_better_ranking(self):
        """
        4 values: [10, 20, 30, 40]. HIC mean = (10+30)/2 = 20.
        PR of 20 in [10,20,30,40]: count(<20)=1, n=4 → 1/3 ≈ 0.3333
        """
        all_values = pd.Series([10.0, 20.0, 30.0, 40.0])
        group_labels = pd.DataFrame({
            "income_group": ["High income", "Low income", "High income", "Low income"],
            "region": ["Region1", "Region1", "Region2", "Region2"],
        })
        result = compute_all_group_mean_percentiles(
            all_values, group_labels, "higher_is_better", "Region1", "R1"
        )
        assert result["mean_pr_HIC"] == pytest.approx(1 / 3, abs=1e-6)

    def test_lower_is_better_inverts(self):
        """
        4 values: [10, 20, 30, 40]. HIC mean = 20.
        Raw PR of 20: 1/3. Lower_is_better inverts: 1 - 1/3 = 2/3.
        """
        all_values = pd.Series([10.0, 20.0, 30.0, 40.0])
        group_labels = pd.DataFrame({
            "income_group": ["High income", "Low income", "High income", "Low income"],
            "region": ["Region1", "Region1", "Region2", "Region2"],
        })
        result = compute_all_group_mean_percentiles(
            all_values, group_labels, "lower_is_better", "Region1", "R1"
        )
        assert result["mean_pr_HIC"] == pytest.approx(2 / 3, abs=1e-6)
```

- [ ] Run to verify failure:

```bash
pytest tests/test_utils2.py::TestComputeAllGroupMeanPercentiles -v
```

Expected: FAIL — `compute_all_group_mean_percentiles` not defined.

### Step 5.2: Implement

- [ ] Add to `src/utils2.py`:

```python
from src.data_inputs import INCOME_GROUP_ABBREV


def compute_all_group_mean_percentiles(
    all_values: pd.Series,
    group_labels_df: pd.DataFrame,
    direction: str,
    region: str,
    region_abbrev: str,
) -> dict[str, float | None]:
    """
    Compute group-mean percentile ranks for all 4 income groups
    and the focal country's region.

    For each group:
      1. Compute mean of raw values for countries in that group.
      2. Rank that mean against all_values using directional_percentile_rank.

    Returns dict like {"mean_pr_HIC": 0.45, ..., "mean_pr_LCN": 0.58}.
    """
    result = {}

    # Income groups
    for abbrev, label in INCOME_GROUP_ABBREV.items():
        mask = group_labels_df["income_group"] == label
        group_vals = all_values[mask].dropna()
        if group_vals.empty:
            result[f"mean_pr_{abbrev}"] = None
            continue
        group_mean = float(group_vals.mean())
        pr = directional_percentile_rank(all_values.dropna(), group_mean, direction)
        result[f"mean_pr_{abbrev}"] = None if np.isnan(pr) else round(pr, 6)

    # Region
    mask = group_labels_df["region"] == region
    group_vals = all_values[mask].dropna()
    if group_vals.empty:
        result[f"mean_pr_{region_abbrev}"] = None
    else:
        group_mean = float(group_vals.mean())
        pr = directional_percentile_rank(all_values.dropna(), group_mean, direction)
        result[f"mean_pr_{region_abbrev}"] = None if np.isnan(pr) else round(pr, 6)

    return result
```

### Step 5.3: Run tests

- [ ] Run:

```bash
pytest tests/test_utils2.py::TestComputeAllGroupMeanPercentiles -v
```

Expected: ALL PASS.

### Step 5.4: Commit

- [ ] Commit:

```bash
git add src/utils2.py tests/test_utils2.py
git commit -m "feat: add compute_all_group_mean_percentiles to utils2.py"
```

---

## Task 6: `compute_benchmark_score` in utils2

**Files:**
- Modify: `src/utils2.py`
- Modify: `tests/test_utils2.py`

### Step 6.1: Write failing tests

- [ ] Add to `tests/test_utils2.py`:

```python
from src.utils2 import compute_benchmark_score


class TestComputeBenchmarkScore:

    def _make_pool(self, values, groups):
        return pd.DataFrame({
            "country_code": [f"C{i}" for i in range(len(values))],
            "value": values,
            "income_group": groups,
            "region": ["R1"] * len(values),
        })

    def test_basic_higher_is_better(self):
        """
        Pool: [10, 50, 100]. Country=50, bench group has [50, 100].
        bench_best=100, world_worst=min=10, wwc=min(10, min(100,50))=10.
        score = (10-50)/(10-100) = -40/-90 = 0.444...
        """
        pool = self._make_pool(
            [10.0, 50.0, 100.0],
            ["A", "B", "B"],
        )
        score = compute_benchmark_score(pool, 50.0, "income_group", "B", "higher_is_better")
        assert score == pytest.approx((10 - 50) / (10 - 100), abs=1e-6)

    def test_basic_lower_is_better(self):
        """
        Pool: [10, 50, 100]. Country=50, bench group has [50, 100].
        bench_best=min(50,100)=50. world_worst=max=100. wwc=max(100, max(50,50))=100.
        score = (100-50)/(100-50) = 1.0
        """
        pool = self._make_pool(
            [10.0, 50.0, 100.0],
            ["A", "B", "B"],
        )
        score = compute_benchmark_score(pool, 50.0, "income_group", "B", "lower_is_better")
        assert score == pytest.approx(1.0)

    def test_none_country_val_returns_nan(self):
        pool = self._make_pool([10.0, 20.0], ["A", "A"])
        result = compute_benchmark_score(pool, None, "income_group", "A", "higher_is_better")
        assert np.isnan(result)

    def test_empty_group_returns_nan(self):
        pool = self._make_pool([10.0, 20.0], ["A", "A"])
        result = compute_benchmark_score(pool, 15.0, "income_group", "B", "higher_is_better")
        assert np.isnan(result)

    def test_empty_pool_returns_nan(self):
        pool = pd.DataFrame(columns=["country_code", "value", "income_group", "region"])
        result = compute_benchmark_score(pool, 10.0, "income_group", "A", "higher_is_better")
        assert np.isnan(result)
```

- [ ] Run to verify failure:

```bash
pytest tests/test_utils2.py::TestComputeBenchmarkScore -v
```

Expected: FAIL — `compute_benchmark_score` not defined.

### Step 6.2: Implement

- [ ] Add to `src/utils2.py`:

```python
def compute_benchmark_score(
    pool_df: pd.DataFrame,
    country_val: float | None,
    bench_col: str,
    bench_label: str,
    direction: str,
) -> float:
    """
    Compute benchmarking score for a country against a benchmark group.

    Returns float score in [0, 1] or np.nan if undefined.
    """
    if country_val is None or pool_df.empty:
        return np.nan

    all_vals = pool_df["value"]
    group_vals = pool_df.loc[pool_df[bench_col] == bench_label, "value"].dropna()

    if group_vals.empty:
        return np.nan

    bench_best = (
        float(group_vals.min()) if direction == "lower_is_better"
        else float(group_vals.max())
    )

    world_worst_raw = (
        float(all_vals.max()) if direction == "lower_is_better"
        else float(all_vals.min())
    )

    world_worst_corr = compute_world_worst_corrected(
        world_worst_raw, bench_best, country_val, direction
    )

    return benchmarking_score(country_val, bench_best, world_worst_corr, direction)
```

### Step 6.3: Run tests

- [ ] Run:

```bash
pytest tests/test_utils2.py::TestComputeBenchmarkScore -v
```

Expected: ALL PASS.

### Step 6.4: Run full utils2 test suite

- [ ] Run:

```bash
pytest tests/test_utils2.py -v
```

Expected: ALL PASS.

### Step 6.5: Commit

- [ ] Commit:

```bash
git add src/utils2.py tests/test_utils2.py
git commit -m "feat: add compute_benchmark_score to utils2.py"
```

---

## Task 7: `preprocess_data_v2` in analysis2

**Files:**
- Create: `src/analysis2.py`
- Create: `tests/test_analysis2.py`

### Step 7.1: Write failing tests for output shape

- [ ] Create `tests/test_analysis2.py`:

```python
"""
Unit tests for src/analysis2.py — v2 orchestration layer.
"""

import numpy as np
import pandas as pd
import pytest

from src.analysis2 import preprocess_data_v2


class TestPreprocessDataV2Keys:

    def test_returns_four_keys(self, analysis_data, analysis_ref, indicator_metadata):
        result = preprocess_data_v2(
            analysis_data, analysis_ref, "PER",
            indicators=["cereal_yield", "water_stress_withdrawal_ratio"],
            indicator_metadata=indicator_metadata,
            aggregation_exclusions=set(),
        )
        assert set(result.keys()) == {
            "values", "percentile_rank",
            "percentile_rank_sector_mean", "distance",
        }


class TestValuesOutput:

    def _run(self, analysis_data, analysis_ref, indicator_metadata):
        return preprocess_data_v2(
            analysis_data, analysis_ref, "PER",
            indicators=["cereal_yield", "water_stress_withdrawal_ratio"],
            indicator_metadata=indicator_metadata,
            aggregation_exclusions=set(),
        )["values"]

    def test_one_row_per_indicator(self, analysis_data, analysis_ref, indicator_metadata):
        values = self._run(analysis_data, analysis_ref, indicator_metadata)
        assert len(values) == 2

    def test_columns(self, analysis_data, analysis_ref, indicator_metadata):
        values = self._run(analysis_data, analysis_ref, indicator_metadata)
        expected_cols = {
            "sector", "indicator_short", "indicator_full", "direction",
            "country_best_year", "country_value",
            "group_mean_income_group", "group_mean_region",
        }
        assert set(values.columns) == expected_cols

    def test_country_value_present(self, analysis_data, analysis_ref, indicator_metadata):
        values = self._run(analysis_data, analysis_ref, indicator_metadata)
        row = values[values["indicator_short"] == "water_stress_withdrawal_ratio"].iloc[0]
        assert row["country_value"] is not None

    def test_both_group_means_present(self, analysis_data, analysis_ref, indicator_metadata):
        values = self._run(analysis_data, analysis_ref, indicator_metadata)
        row = values[values["indicator_short"] == "water_stress_withdrawal_ratio"].iloc[0]
        assert row["group_mean_income_group"] is not None
        assert row["group_mean_region"] is not None


class TestPercentileRankOutput:

    def _run(self, analysis_data, analysis_ref, indicator_metadata):
        return preprocess_data_v2(
            analysis_data, analysis_ref, "PER",
            indicators=["cereal_yield", "water_stress_withdrawal_ratio"],
            indicator_metadata=indicator_metadata,
            aggregation_exclusions=set(),
        )["percentile_rank"]

    def test_has_global_best_year(self, analysis_data, analysis_ref, indicator_metadata):
        pr = self._run(analysis_data, analysis_ref, indicator_metadata)
        assert "global_best_year" in pr.columns

    def test_has_direction_and_sub_category(self, analysis_data, analysis_ref, indicator_metadata):
        pr = self._run(analysis_data, analysis_ref, indicator_metadata)
        assert "direction" in pr.columns
        assert "sub_category" in pr.columns

    def test_has_income_group_columns(self, analysis_data, analysis_ref, indicator_metadata):
        pr = self._run(analysis_data, analysis_ref, indicator_metadata)
        for col in ["mean_pr_HIC", "mean_pr_LMI", "mean_pr_UMI", "mean_pr_LIC"]:
            assert col in pr.columns

    def test_has_region_column(self, analysis_data, analysis_ref, indicator_metadata):
        pr = self._run(analysis_data, analysis_ref, indicator_metadata)
        # PER is in LCN
        assert "mean_pr_LCN" in pr.columns


class TestPercentileRankSectorMeanOutput:

    def _run(self, analysis_data, analysis_ref, indicator_metadata):
        return preprocess_data_v2(
            analysis_data, analysis_ref, "PER",
            indicators=["cereal_yield", "water_stress_withdrawal_ratio"],
            indicator_metadata=indicator_metadata,
            aggregation_exclusions=set(),
        )["percentile_rank_sector_mean"]

    def test_one_row_per_sector(self, analysis_data, analysis_ref, indicator_metadata):
        sm = self._run(analysis_data, analysis_ref, indicator_metadata)
        # 2 indicators in 2 sectors → 2 rows
        assert len(sm) == 2
        assert set(sm["sector"]) == {"Agriculture", "Water"}

    def test_has_pr_columns(self, analysis_data, analysis_ref, indicator_metadata):
        sm = self._run(analysis_data, analysis_ref, indicator_metadata)
        assert "country_pr" in sm.columns
        assert "mean_pr_LCN" in sm.columns  # PER's region

    def test_values_scaled_0_to_100(self, analysis_data, analysis_ref, indicator_metadata):
        sm = self._run(analysis_data, analysis_ref, indicator_metadata)
        for col in ["country_pr"]:
            vals = sm[col].dropna()
            assert all(0 <= v <= 100 for v in vals)

    def test_aggregation_exclusions_applied(self, analysis_data, analysis_ref, indicator_metadata):
        result = preprocess_data_v2(
            analysis_data, analysis_ref, "PER",
            indicators=["cereal_yield", "water_stress_withdrawal_ratio"],
            indicator_metadata=indicator_metadata,
            aggregation_exclusions={"cereal_yield"},
        )["percentile_rank_sector_mean"]
        # cereal_yield excluded → Agriculture sector has no indicators → no row
        sectors = set(result["sector"]) if not result.empty else set()
        assert "Agriculture" not in sectors


class TestDistanceOutput:

    def _run(self, analysis_data, analysis_ref, indicator_metadata):
        return preprocess_data_v2(
            analysis_data, analysis_ref, "PER",
            indicators=["cereal_yield", "water_stress_withdrawal_ratio"],
            indicator_metadata=indicator_metadata,
            aggregation_exclusions=set(),
        )["distance"]

    def test_long_format_two_rows_per_indicator(self, analysis_data, analysis_ref, indicator_metadata):
        dist = self._run(analysis_data, analysis_ref, indicator_metadata)
        # 2 indicators × 2 benchmark types = 4 rows (or fewer if some are skipped)
        for ind in ["cereal_yield", "water_stress_withdrawal_ratio"]:
            ind_rows = dist[dist["indicator_short"] == ind]
            benchmark_types = set(ind_rows["benchmark_type"])
            assert benchmark_types == {"income_group", "region"}

    def test_columns(self, analysis_data, analysis_ref, indicator_metadata):
        dist = self._run(analysis_data, analysis_ref, indicator_metadata)
        expected = {
            "sector", "indicator_short", "indicator_full", "direction",
            "sub_category", "benchmark_type", "benchmark_score",
        }
        assert set(dist.columns) == expected

    def test_benchmark_score_in_range(self, analysis_data, analysis_ref, indicator_metadata):
        dist = self._run(analysis_data, analysis_ref, indicator_metadata)
        scores = dist["benchmark_score"].dropna()
        assert all(0 <= s <= 1 for s in scores)
```

- [ ] Run to verify failure:

```bash
pytest tests/test_analysis2.py -v
```

Expected: FAIL — `src.analysis2` does not exist.

### Step 7.2: Implement `preprocess_data_v2`

- [ ] Create `src/analysis2.py`:

```python
"""
analysis2.py
============
Layer 3 – V2 analysis orchestration.

Single entry point: preprocess_data_v2()
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from src.data_inputs import (
    INCOME_GROUP_ABBREV,
    REGION_FULL_TO_ABBREV,
)
from src.utils import (
    get_best_year_for_indicator,
    get_country_classification,
    get_global_best_year,
)
from src.utils2 import (
    build_global_percentile_rank_table,
    compute_all_group_mean_percentiles,
    compute_benchmark_score,
    resolve_country_window,
)


def _to_df(rows: list[dict], sort_cols: list[str]) -> pd.DataFrame:
    """Convert a list of row dicts to a sorted DataFrame."""
    if not rows:
        return pd.DataFrame()
    return pd.DataFrame(rows).sort_values(sort_cols).reset_index(drop=True)


def preprocess_data_v2(
    data: pd.DataFrame,
    ref: pd.DataFrame,
    country_code: str,
    indicators: list[str],
    indicator_metadata: dict[str, dict],
    aggregation_exclusions: set[str],
) -> dict[str, pd.DataFrame]:
    """
    Run the v2 analysis for one country.

    Returns dict with keys:
        "values", "percentile_rank", "percentile_rank_sector_mean", "distance"
    """
    # ── Step 1: Classification ──────────────────────────────────────
    classification = get_country_classification(ref, country_code)
    region = classification["region"]
    income_group = classification["income_group"]
    region_abbrev = REGION_FULL_TO_ABBREV.get(region, "REGION")

    # ── Step 2: Build values + cache pools for distance ─────────────
    values_rows = []
    pools = {}  # {indicator: (country_val, pool_df)} — reused in Step 5

    for ind in indicators:
        meta = indicator_metadata.get(ind, {})
        country_best_year = get_best_year_for_indicator(data, ind, country_code)
        country_val, pool_df = resolve_country_window(
            data, country_code, ind, country_best_year
        )
        pools[ind] = (country_val, pool_df, country_best_year)

        if country_val is None or pool_df.empty:
            continue

        ig_vals = pool_df.loc[pool_df["income_group"] == income_group, "value"].dropna()
        rg_vals = pool_df.loc[pool_df["region"] == region, "value"].dropna()

        values_rows.append({
            "sector": meta.get("sector", ""),
            "indicator_short": ind,
            "indicator_full": meta.get("full_name", ind),
            "direction": meta.get("direction", "higher_is_better"),
            "country_best_year": country_best_year,
            "country_value": round(country_val, 6),
            "group_mean_income_group": round(float(ig_vals.mean()), 6) if not ig_vals.empty else None,
            "group_mean_region": round(float(rg_vals.mean()), 6) if not rg_vals.empty else None,
        })

    # ── Step 3: Build percentile_rank ───────────────────────────────
    global_best_years = {
        ind: get_global_best_year(data, ind) for ind in indicators
    }
    pr_table = build_global_percentile_rank_table(
        data, global_best_years, indicator_metadata
    )

    pr_rows = []
    for ind in indicators:
        gby = global_best_years.get(ind)
        if gby is None:
            continue

        meta = indicator_metadata.get(ind, {})
        direction = meta.get("direction", "higher_is_better")

        pr_slice = pr_table[pr_table["indicator_short"] == ind]
        if pr_slice.empty:
            continue

        # Country PR
        country_pr_row = pr_slice[pr_slice["country_code"] == country_code]
        if not country_pr_row.empty:
            _raw_pr = float(country_pr_row.iloc[0]["percentile_rank"])
            country_pr = None if np.isnan(_raw_pr) else round(_raw_pr, 6)
        else:
            country_pr = None

        # Join with group labels
        ind_year_data = data[
            (data["indicator_short"] == ind) & (data["year"] == gby)
        ]
        group_labels = (
            ind_year_data[["country_code", "income_group", "region"]]
            .drop_duplicates(subset=["country_code"])
            .set_index("country_code")
        )
        pr_with_groups = pr_slice.set_index("country_code").join(group_labels, how="left")

        # Group mean PRs
        group_pr_cols = compute_all_group_mean_percentiles(
            pr_with_groups["value"],
            pr_with_groups[["income_group", "region"]],
            direction,
            region,
            region_abbrev,
        )

        pr_rows.append({
            "sector": meta.get("sector", ""),
            "indicator_short": ind,
            "indicator_full": meta.get("full_name", ind),
            "direction": direction,
            "sub_category": meta.get("sub_category"),
            "global_best_year": gby,
            "country_pr": country_pr,
            **group_pr_cols,
        })

    # ── Step 4: Build percentile_rank_sector_mean ───────────────────
    df_pr = _to_df(pr_rows, ["sector", "indicator_short"])
    df_pr_sector_mean = _build_sector_means_v2(
        df_pr, region_abbrev, aggregation_exclusions, indicator_metadata
    )

    # ── Step 5: Build distance ──────────────────────────────────────
    distance_rows = []
    for ind in indicators:
        meta = indicator_metadata.get(ind, {})
        direction = meta.get("direction", "higher_is_better")
        country_val, pool_df, _ = pools.get(ind, (None, pd.DataFrame(), None))

        if country_val is None or pool_df.empty:
            continue

        for bench_type in ["income_group", "region"]:
            bench_label = income_group if bench_type == "income_group" else region
            score = compute_benchmark_score(
                pool_df, country_val, bench_type, bench_label, direction
            )
            distance_rows.append({
                "sector": meta.get("sector", ""),
                "indicator_short": ind,
                "indicator_full": meta.get("full_name", ind),
                "direction": direction,
                "sub_category": meta.get("sub_category"),
                "benchmark_type": bench_type,
                "benchmark_score": score,
            })

    return {
        "values": _to_df(values_rows, ["sector", "indicator_short"]),
        "percentile_rank": df_pr,
        "percentile_rank_sector_mean": df_pr_sector_mean,
        "distance": _to_df(distance_rows, ["sector", "indicator_short"]),
    }


def _build_sector_means_v2(
    df_pr: pd.DataFrame,
    region_abbrev: str,
    aggregation_exclusions: set[str],
    indicator_metadata: dict[str, dict],
) -> pd.DataFrame:
    """
    Sector-level mean percentile ranks from per-indicator PR rows.

    Same sub-category weighting logic as v1's _build_sector_means,
    but looks up sub_category from indicator_metadata.
    """
    if df_pr.empty:
        return pd.DataFrame()

    pr_cols = [
        "mean_pr_HIC", "mean_pr_LMI", "mean_pr_UMI",
        "mean_pr_LIC", f"mean_pr_{region_abbrev}", "country_pr",
    ]
    sector_rows = []

    for sect, grp in df_pr.groupby("sector"):
        grp_included = grp[~grp["indicator_short"].isin(aggregation_exclusions)].copy()
        if grp_included.empty:
            continue

        grp_included = grp_included.copy()
        grp_included["sub_category"] = grp_included["indicator_short"].map(
            lambda x: indicator_metadata.get(x, {}).get("sub_category")
        ).fillna("__ungrouped__")

        row = {"sector": sect}
        for col in pr_cols:
            if col in grp_included.columns:
                sub_means = []
                for _, sub_grp in grp_included.groupby("sub_category"):
                    vals = pd.to_numeric(sub_grp[col], errors="coerce").dropna()
                    if not vals.empty:
                        sub_means.append(float(vals.mean()))
                row[col] = round(float(np.mean(sub_means) * 100), 2) if sub_means else None
        sector_rows.append(row)

    return _to_df(sector_rows, ["sector"])
```

### Step 7.3: Run tests

- [ ] Run:

```bash
pytest tests/test_analysis2.py -v
```

Expected: ALL PASS.

### Step 7.4: Commit

- [ ] Commit:

```bash
git add src/analysis2.py tests/test_analysis2.py
git commit -m "feat: add preprocess_data_v2 in analysis2.py"
```

---

## Task 8: v2 endpoint in main.py

**Files:**
- Modify: `main.py`
- Modify: `tests/test_main.py`

### Step 8.1: Write failing tests

- [ ] Add to `tests/test_main.py`:

```python
class TestV2GetDataEndpoint:

    def test_returns_200(self, client):
        resp = client.get("/v2/get_data", params={"country": "PER"})
        assert resp.status_code == 200

    def test_response_has_four_keys(self, client):
        resp = client.get("/v2/get_data", params={"country": "PER"})
        data = resp.json()
        assert set(data.keys()) == {
            "values", "percentile_rank",
            "percentile_rank_sector_mean", "distance",
        }

    def test_no_benchmark_param_needed(self, client):
        resp = client.get("/v2/get_data", params={"country": "PER"})
        assert resp.status_code == 200

    def test_unknown_country_returns_404(self, client):
        resp = client.get("/v2/get_data", params={"country": "ZZZ"})
        assert resp.status_code == 404

    def test_missing_country_param_returns_422(self, client):
        resp = client.get("/v2/get_data")
        assert resp.status_code == 422

    def test_values_no_nan_in_json(self, client):
        """No NaN should leak into JSON response."""
        resp = client.get("/v2/get_data", params={"country": "PER"})
        import json
        text = resp.text
        assert "NaN" not in text
        assert "Infinity" not in text

    def test_distance_has_both_benchmark_types(self, client):
        resp = client.get("/v2/get_data", params={"country": "PER"})
        distance = resp.json()["distance"]
        types = {r["benchmark_type"] for r in distance}
        assert types == {"income_group", "region"}
```

- [ ] Update the `main_module` fixture in `tests/test_main.py`:

After Task 1, `data_inputs.py` calls `load_indicator_catalogue()` at import time, which reads the CSV file via `open()`. The existing `patch("builtins.open", MagicMock())` will interfere. Fix by also patching `load_indicator_catalogue` to return a static list, and adding `_indicator_metadata` to the module.

Replace the existing `main_module` fixture's patch block with:

```python
@pytest.fixture(scope="module")
def main_module():
    data = _make_analysis_data()
    ref = _make_analysis_ref()

    mock_catalogue = [
        {"short_name": "cereal_yield", "full_name": "Cereal yield (kg per hectare)",
         "sector": "Agriculture", "direction": "higher_is_better", "sub_category": "Production"},
        {"short_name": "water_stress_withdrawal_ratio",
         "full_name": "Level of water stress: freshwater withdrawal as a proportion of available freshwater resources",
         "sector": "Water", "direction": "lower_is_better", "sub_category": "Water resources"},
    ]

    with patch("src.data_inputs.load_indicator_catalogue", return_value=mock_catalogue), \
         patch("src.data_inputs.load_raw_data", return_value=data), \
         patch("src.data_inputs.load_country_reference", return_value=ref), \
         patch("src.data_inputs.yaml.safe_load", return_value={
             "Agriculture": ["cereal_yield"],
             "Water": ["water_stress_withdrawal_ratio"],
         }), \
         patch("builtins.open", MagicMock()):

        if "main" in sys.modules:
            del sys.modules["main"]
        mod = importlib.import_module("main")
        mod._data = data
        mod._ref = ref
        mod._indicators = ["cereal_yield", "water_stress_withdrawal_ratio"]
        mod._aggregation_exclusions = set()
        mod._indicator_metadata = {
            "cereal_yield": {
                "direction": "higher_is_better",
                "sector": "Agriculture",
                "full_name": "Cereal yield (kg per hectare)",
                "sub_category": "Production",
            },
            "water_stress_withdrawal_ratio": {
                "direction": "lower_is_better",
                "sector": "Water",
                "full_name": "Level of water stress: freshwater withdrawal as a proportion of available freshwater resources",
                "sub_category": "Water resources",
            },
        }
        yield mod
```

- [ ] Run to verify failure:

```bash
pytest tests/test_main.py::TestV2GetDataEndpoint -v
```

Expected: FAIL — endpoint not found (404 for all).

### Step 8.2: Implement v2 endpoint

- [ ] Add import to `main.py`:

```python
from src.data_inputs import build_indicator_metadata
from src.analysis2 import preprocess_data_v2
```

- [ ] Add module-level var after `_ref`:

```python
_indicator_metadata = build_indicator_metadata()
```

- [ ] Add endpoint to `main.py`:

```python
@app.get("/v2/get_data", response_class=JSONResponse)
def get_data_v2(
    country: str = Query(..., description="ISO-3 country code, e.g. 'PER'"),
):
    """
    Run the v2 analysis for one country.

    Both income_group and region benchmarks are included in the response.

    Returns a JSON object with four keys:
    - **values** – raw indicator values with group means for both benchmark types
    - **percentile_rank** – percentile ranks at global best year
    - **percentile_rank_sector_mean** – sector-level mean percentile ranks
    - **distance** – benchmarking scores for both benchmark types
    """
    available = _data["country_code"].dropna().unique().tolist()
    if country not in available:
        raise HTTPException(
            status_code=404,
            detail=f"Country '{country}' not found in dataset.",
        )

    try:
        result = preprocess_data_v2(
            _data, _ref, country_code=country,
            indicators=_indicators,
            indicator_metadata=_indicator_metadata,
            aggregation_exclusions=_aggregation_exclusions,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(
            status_code=500, detail=f"Internal error: {exc}"
        ) from exc

    return JSONResponse(content=_serialize(result))
```

### Step 8.3: Run tests

- [ ] Run v2 endpoint tests:

```bash
pytest tests/test_main.py::TestV2GetDataEndpoint -v
```

Expected: ALL PASS.

- [ ] Run all main tests to verify v1 is unbroken:

```bash
pytest tests/test_main.py -v
```

Expected: ALL PASS.

### Step 8.4: Commit

- [ ] Commit:

```bash
git add main.py tests/test_main.py
git commit -m "feat: add GET /v2/get_data endpoint"
```

---

## Task 9: Full test suite and coverage check

**Files:** None (verification only)

### Step 9.1: Run full test suite

- [ ] Run:

```bash
pytest -v
```

Expected: ALL PASS — both v1 and v2 tests green.

### Step 9.2: Check coverage

- [ ] Run:

```bash
pytest --cov=src --cov=main --cov-report=term-missing
```

Expected coverage targets:
- `src/utils2.py`: 95%+
- `src/analysis2.py`: 80%+
- `main.py`: 85%+
- All existing modules: unchanged or improved

### Step 9.3: Verify v1 endpoints still work

- [ ] Run v1-specific tests:

```bash
pytest tests/test_main.py::TestGetDataEndpoint -v
pytest tests/test_analysis.py -v
```

Expected: ALL PASS — v1 completely untouched.
