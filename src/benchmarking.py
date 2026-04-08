"""
benchmarking.py
===============
Layer 2.5 – peer-group benchmarking helpers.

Higher-level pure functions that compose primitives from utils.py.
No file I/O, no global state.

Functions
---------
resolve_country_window          Extract country value and comparison pool for one indicator/year
build_global_percentile_rank_table  Thin wrapper around build_percentile_rank_table
compute_all_group_mean_percentiles  Mean PRs for all income groups + focal region
classify_relative_performance   Country PR vs region/income-group means → label
compute_benchmark_score         Benchmarking score from a pool DataFrame
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from src.data_inputs import INCOME_GROUP_ABBREV, UNCLASSIFIED_INCOME_GROUP_CODE
from src.utils import (
    MIN_YEAR_CUTOFF,
    YEAR_SENTINEL,
    benchmarking_score,
    build_percentile_rank_table,
    compute_world_worst_corrected,
    directional_percentile_rank,
    group_mean_percentile,
)


# ---------------------------------------------------------------------------
# Function 1: resolve_country_window
# ---------------------------------------------------------------------------

def resolve_country_window(
    data: pd.DataFrame,
    country_code: str,
    indicator: str,
    country_year: int | str | None,
) -> tuple[float | None, pd.DataFrame]:
    """
    Return (country_value, pool_df) for the given indicator and year window.

    When country_year is None, returns (None, empty DataFrame).
    When country_year is YEAR_SENTINEL, both the country value and pool are
    built from per-country post-2010 averages.
    Otherwise a single-year slice is used.

    pool_df columns: country_code, value, region_code, income_group_code.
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
            region_code=("region_code", "first"),
            income_group_code=("income_group_code", "first"),
        )
        .reset_index()
        .dropna(subset=["value"])
    )
    country_rows = pool_df[pool_df["country_code"] == country_code]["value"]
    country_val = float(country_rows.iloc[0]) if not country_rows.empty else None
    return country_val, pool_df


# ---------------------------------------------------------------------------
# Function 2: build_global_percentile_rank_table
# ---------------------------------------------------------------------------

def build_global_percentile_rank_table(
    data: pd.DataFrame,
    global_best_years: dict[str, int | str | None],
    indicator_metadata: dict[str, dict],
) -> pd.DataFrame:
    """
    Thin wrapper around build_percentile_rank_table.

    Pre-filters None/sentinel years and extracts a flat {indicator: direction}
    dict from indicator_metadata.

    Returns DataFrame with columns:
        country_code, indicator_short, year, value, percentile_rank
    """
    # Filter out None years (build_percentile_rank_table already skips
    # None and YEAR_SENTINEL, but we filter here for clarity)
    filtered_years = {
        ind: yr for ind, yr in global_best_years.items()
        if yr is not None
    }

    # Extract flat direction dict from metadata
    indicator_directions = {
        ind: meta["direction"]
        for ind, meta in indicator_metadata.items()
    }

    return build_percentile_rank_table(data, filtered_years, indicator_directions)


# ---------------------------------------------------------------------------
# Function 3: compute_all_group_mean_percentiles
# ---------------------------------------------------------------------------

def compute_all_group_mean_percentiles(
    all_values: pd.Series,
    group_labels_df: pd.DataFrame,
    direction: str,
    region_code: str,
) -> dict[str, float | None]:
    """
    Compute mean percentile ranks for all 4 income groups + focal country's region.

    For each group: mean of raw values -> rank that mean against all_values
    using directional_percentile_rank.

    Parameters
    ----------
    all_values       : Series of raw indicator values (indexed by country_code)
    group_labels_df  : DataFrame with columns income_group_code, region_code
                       (indexed by country_code)
    direction        : "higher_is_better" or "lower_is_better"
    region_code      : focal country's region code (e.g. "LCN")

    The "Not classified" income group (INX) is intentionally excluded — it is
    not a meaningful peer set, so no ``mean_pr_INX`` key appears in the result.

    Returns
    -------
    dict like {"mean_pr_HIC": 0.45, ..., "mean_pr_LCN": 0.58}. None for empty groups.
    """
    result = {}

    for abbrev in INCOME_GROUP_ABBREV.keys():
        if abbrev == UNCLASSIFIED_INCOME_GROUP_CODE:
            continue
        mean_pr = group_mean_percentile(
            all_values,
            group_labels_df["income_group_code"],
            abbrev,
            direction,
        )
        result[f"mean_pr_{abbrev}"] = mean_pr

    # Focal country's region
    region_mean = group_mean_percentile(
        all_values,
        group_labels_df["region_code"],
        region_code,
        direction,
    )
    result[f"mean_pr_{region_code}"] = region_mean

    return result


# ---------------------------------------------------------------------------
# Function 4: classify_relative_performance
# ---------------------------------------------------------------------------

def classify_relative_performance(
    country_pr: float | None,
    region_mean_pr: float | None,
    income_group_mean_pr: float | None,
) -> str | None:
    """
    Classify a country's performance relative to its region and income group.

    Compares the country's percentile rank against both the region mean PR
    and income group mean PR. Returns one of:
        "beat_both"         — country PR > both group means
        "beat_region"       — country PR > region mean only
        "beat_income_group" — country PR > income group mean only
        "beat_none"         — country PR ≤ both group means

    Returns None if country_pr or both comparison values are None.
    """
    if country_pr is None:
        return None
    if region_mean_pr is None and income_group_mean_pr is None:
        return None

    beats_region = region_mean_pr is not None and country_pr > region_mean_pr
    beats_ig = income_group_mean_pr is not None and country_pr > income_group_mean_pr

    if beats_region and beats_ig:
        return "beat_both"
    elif beats_region:
        return "beat_region"
    elif beats_ig:
        return "beat_income_group"
    else:
        return "beat_none"


# ---------------------------------------------------------------------------
# Function 5: compute_benchmark_score
# ---------------------------------------------------------------------------

def compute_benchmark_score(
    pool_df: pd.DataFrame,
    country_val: float | None,
    bench_col: str,
    bench_label: str,
    direction: str,
) -> float:
    """
    Compute benchmarking score from a pool DataFrame.

    Steps:
    1. bench_best = min/max of group values depending on direction
    2. world_worst = max/min of all pool values depending on direction
    3. world_worst_corrected via compute_world_worst_corrected
    4. Final score via benchmarking_score

    Returns float score or np.nan.
    """
    if country_val is None or pool_df.empty:
        return np.nan

    all_vals = pool_df["value"]

    # Benchmark group best value
    group_vals = pool_df.loc[
        pool_df[bench_col] == bench_label, "value"
    ].dropna()
    if group_vals.empty:
        return np.nan

    bench_best = (
        float(group_vals.min()) if direction == "lower_is_better"
        else float(group_vals.max())
    )

    # World worst (uncorrected)
    world_worst_raw = (
        float(all_vals.max()) if direction == "lower_is_better"
        else float(all_vals.min())
    )

    # World worst corrected
    world_worst_corr = compute_world_worst_corrected(
        world_worst_raw, bench_best, country_val, direction
    )

    # Benchmarking score
    return benchmarking_score(country_val, bench_best, world_worst_corr, direction)
