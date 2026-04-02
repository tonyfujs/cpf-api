"""
utils.py
========
Layer 2 – Formula reimplementations.

All functions are pure: they take DataFrames / arrays as input and return
computed values. No file I/O, no global state.

Missing-value conventions
-------------------------
- None     : returned by lookup functions when no matching data exists
- np.nan   : returned by calculation functions when the result is mathematically undefined
- YEAR_SENTINEL (">2010") : sentinel year indicating post-2010 averaging fallback

Formula map
-----------
get_best_year_for_indicator()   Excel: best_year_ global logic (Notes sheet)
get_global_best_year()          Year with max country coverage globally per indicator
get_country_value()             Excel: AVERAGEIFS(Data!G, indicator, country, year)
percentile_rank_inc()           Excel: PERCENTRANK.INC(array, x)
directional_percentile_rank()   Excel: IF(LEFT(col,1)="*", 1−PR, PR)
benchmarking_score()            Excel: (worst_corr − country) / (worst_corr − bench_best)
compute_world_worst_corrected() Excel: cap worst so it stays on the correct side
group_mean_percentile()         Excel: AVERAGEIF(group_col, label, pr_col)
get_country_classification()    Excel: INDEX/MATCH on Ref sheet
build_percentile_rank_table()   Full (country × indicator) PR table for given years
"""

from __future__ import annotations

import warnings
from typing import Callable

import numpy as np
import pandas as pd

# Type alias for pluggable ranking functions.
# Signature: (all_values, target_value, direction) -> percentile_rank
RankFn = Callable[[pd.Series, float, str], float]

# ---------------------------------------------------------------------------
# Constants (mirror Notes sheet rules)
# ---------------------------------------------------------------------------
MIN_COUNTRIES_FOR_LATEST = 80    # threshold for using country's max year
MIN_YEAR_CUTOFF          = 2010  # fallback: must be after this year
YEAR_SENTINEL            = ">2010"  # sentinel returned when no valid year meets threshold


# ---------------------------------------------------------------------------
# Best year selection
# ---------------------------------------------------------------------------

def get_best_year_for_indicator(
    data: pd.DataFrame,
    indicator: str,
    country_code: str,
) -> int | str | None:
    """
    Country-specific best year (used for the focal country's indicator value
    and for the 'Data for Graphs' / 'Tables' outputs).

    Rules (Notes sheet):
      1. Take the country's most recent year with data.
      2. If > 80 countries globally have non-null data in that year → use it.
      3. Otherwise → return YEAR_SENTINEL (">2010"). The caller is responsible
         for averaging all post-2010 observations for the country and comparison pool.

    Returns
    -------
    int year | ">2010" (no valid post-2010 year found) | None (no data at all)
    """
    ind_data     = data[data["indicator_short"] == indicator]
    country_rows = ind_data[ind_data["country_code"] == country_code]
    country_years = country_rows["year"].dropna()

    if country_years.empty:
        return None

    max_year = int(country_years.max())

    # Mirror Excel: COUNTIFS(Data!C, indicator, Data!F, max_year, Data!G, "<>")
    # Counts rows with a non-null value — excludes NaN / blank but includes zero.
    count_max_year = ind_data[
        (ind_data["year"] == max_year) & (ind_data["value"].notna())
    ]["country_code"].nunique()
    # Excel uses strict ">80", not ">=80"
    if count_max_year > MIN_COUNTRIES_FOR_LATEST:
        return max_year

    # Coverage at max year is below threshold.
    # Excel sets selected_year = ">2010" and then uses AVERAGEIFS with criteria ">2010",
    # which in Excel means "average over all years strictly greater than 2010".
    # The ">2010" sentinel tells the caller to average all post-2010 observations
    # for both the focal country and the comparison pool.
    return YEAR_SENTINEL


def get_global_best_year(
    data: pd.DataFrame,
    indicator: str,
) -> int | None:
    """
    Global best year for an indicator (used for Bar Chart_Global group means).

    This is the year with the highest number of countries with data globally,
    equivalent to the 'best year global' column in the Query sheet and the
    year stored in the Master2 sheet column headers.

    Returns int year or None if no data.
    """
    ind_data = data[data["indicator_short"] == indicator]
    if ind_data.empty:
        return None
    coverage = (
        ind_data[ind_data["value"].notna()]
        .groupby("year")["country_code"]
        .nunique()
    )
    if coverage.empty:
        return None
    best_global_year = int(coverage.idxmax())
    return best_global_year


# ---------------------------------------------------------------------------
# Country value lookup
# ---------------------------------------------------------------------------

def get_country_value(
    data: pd.DataFrame,
    country_code: str,
    indicator: str,
    year: int | str,
) -> float | None:
    """
    AVERAGEIFS(Data!G, Data!C=indicator, Data!D=country_code, Data!F=year)

    Returns the mean indicator value for the country in the given year,
    or None if no matching rows exist.
    """
    if year is None or year == YEAR_SENTINEL:
        return None
    mask = (
        (data["indicator_short"] == indicator)
        & (data["country_code"]  == country_code)
        & (data["year"]          == year)
    )
    vals = data.loc[mask, "value"].dropna()
    return float(vals.mean()) if not vals.empty else None


# ---------------------------------------------------------------------------
# Percentile rank
# ---------------------------------------------------------------------------

def percentile_rank_inc(values: pd.Series, target: float) -> float:
    """
    Excel PERCENTRANK.INC(array, x).

    Returns (count of values ≤ target − 1) / (n − 1).
    Result is in [0, 1].

    Returns NaN if:
    - array is empty (n = 0)
    - target is below the minimum of the array (Excel returns #N/A)

    Returns 0.0 for a single-element array (n = 1) — a deliberate deviation
    from Excel (#DIV/0!) to avoid propagating errors for sparse data.
    """
    arr = values.dropna().values
    n   = len(arr)
    if n == 0:
        return np.nan
    if n == 1:
        return 0.0
    if np.sum(arr <= target) == 0:
        return np.nan  # target below all values → Excel #N/A
    if target > arr.max():
        return 1.0     # target above maximum → rank 1
    return np.sum(arr < target) / (n - 1)


_VALID_DIRECTIONS = {"lower_is_better", "higher_is_better"}


def directional_percentile_rank(
    values: pd.Series,
    target: float,
    direction: str,
) -> float:
    """
    Excel: IF(LEFT(col_header, 1) = "*", 1 − PERCENTRANK.INC(…), PERCENTRANK.INC(…))

    direction = "lower_is_better"  → rank is inverted (low raw value = high rank)
    direction = "higher_is_better" → standard rank

    Returns a value in [0, 1] where 1 = best performance.

    Raises ValueError for unrecognised direction strings.
    """
    if direction not in _VALID_DIRECTIONS:
        raise ValueError(
            f"direction must be one of {_VALID_DIRECTIONS}, got '{direction}'"
        )
    raw = percentile_rank_inc(values, target)
    if np.isnan(raw):
        return np.nan
    return (1.0 - raw) if direction == "lower_is_better" else raw


# ---------------------------------------------------------------------------
# Benchmarking score
# ---------------------------------------------------------------------------

def benchmarking_score(
    country_value: float,
    benchmark_best: float,
    world_worst_corrected: float,
    direction: str,         # not used in formula (symmetric); retained for call-site context
) -> float:
    """
    Excel (Query sheet col AC):
        score = (world_worst_corrected − country_value)
              / (world_worst_corrected − benchmark_best)

    Returns
    -------
    float in [0, 1]  – normalised score
    np.nan           – any input is missing, denominator is zero, or score outside [0, 1]
    """
    if any(pd.isna(v) for v in [country_value, benchmark_best, world_worst_corrected]):
        return np.nan

    denom = world_worst_corrected - benchmark_best
    if denom == 0:
        return np.nan

    score = (world_worst_corrected - country_value) / denom
    if score < 0 or score > 1:
        return np.nan
    return round(score, 6)


def compute_world_worst_corrected(
    world_worst: float,
    benchmark_best: float,
    country_value: float,
    direction: str,
) -> float:
    """
    Excel (Query sheet col AA):
        lower_is_better:  max(world_worst, max(benchmark_best, country_value))
        higher_is_better: min(world_worst, min(benchmark_best, country_value))

    Ensures world_worst stays on the correct side of both benchmark_best
    and country_value so the benchmarking score is well-defined.

    Returns NaN if any numeric input is None or NaN.
    Raises ValueError for unrecognised direction strings.
    """
    if any(pd.isna(v) for v in [world_worst, benchmark_best, country_value]):
        return np.nan
    if direction not in _VALID_DIRECTIONS:
        raise ValueError(
            f"direction must be one of {_VALID_DIRECTIONS}, got '{direction}'"
        )
    if direction == "lower_is_better":
        return max(world_worst, max(benchmark_best, country_value))
    else:
        return min(world_worst, min(benchmark_best, country_value))


# ---------------------------------------------------------------------------
# Group mean percentile
# ---------------------------------------------------------------------------

def group_mean_percentile(
    all_values: pd.Series,
    group_labels: pd.Series,
    target_group: str,
    direction: str,
) -> float | None:
    """
    Percentile rank of the group's mean value against the global distribution.

    Steps:
      1. Average the raw values for countries in target_group.
      2. Rank that average against all_values using directional_percentile_rank.

    Returns a value in [0, 1] where 1 = best performance,
    or None if the group has no members with data or the rank is NaN.
    """
    mask = group_labels == target_group
    group_vals = all_values[mask].dropna()
    if group_vals.empty:
        return None
    group_mean = float(group_vals.mean())
    all_valid = all_values.dropna()
    pr = directional_percentile_rank(all_valid, group_mean, direction)
    return None if np.isnan(pr) else pr


# ---------------------------------------------------------------------------
# Country classification lookup
# ---------------------------------------------------------------------------

def get_country_classification(
    ref: pd.DataFrame,
    country_code: str,
    fields: list[str] | None = None,
) -> dict[str, str | None]:
    """
    Excel: INDEX/MATCH on the Ref sheet.

    Parameters
    ----------
    fields : columns to extract. Defaults to ["region", "income_group"].

    Returns dict with requested fields, or None values if country not found.
    """
    if fields is None:
        fields = ["region", "income_group"]
    row = ref[ref["country_code"] == country_code]
    if row.empty:
        return {f: None for f in fields}
    return {f: row.iloc[0].get(f) for f in fields}


# ---------------------------------------------------------------------------
# Percentile rank table builder
# ---------------------------------------------------------------------------

def build_percentile_rank_table(
    data: pd.DataFrame,
    best_years: dict[str, int | str | None],
    indicator_directions: dict[str, str],
    rank_fn: RankFn | None = None,
) -> pd.DataFrame:
    """
    Compute directional percentile ranks for every (country, indicator) pair.

    Parameters
    ----------
    data                 : tidy DataFrame from load_raw_data()
    best_years           : {indicator_short: year}  (use get_best_year_for_indicator
                           or get_global_best_year depending on context)
    indicator_directions : {indicator_short: "lower_is_better" | "higher_is_better"}
    rank_fn              : optional custom ranking function with signature
                           (values: Series, target: float, direction: str) -> float.
                           Defaults to directional_percentile_rank.

    Returns
    -------
    DataFrame with columns:
        country_code, indicator_short, year, value, percentile_rank (0–1)
    """
    records = []

    for indicator, year in best_years.items():
        if year is None:
            continue

        if indicator not in indicator_directions:
            warnings.warn(
                f"No direction found for indicator '{indicator}', "
                f"defaulting to 'higher_is_better'",
                stacklevel=2,
            )
        direction = indicator_directions.get(indicator, "higher_is_better")

        if year == YEAR_SENTINEL:
            # Post-2010 per-country averages (mirrors _resolve_country_window)
            ind_data = data[
                (data["indicator_short"] == indicator)
                & (data["year"] > MIN_YEAR_CUTOFF)
            ]
        else:
            ind_data = data[
                (data["indicator_short"] == indicator) & (data["year"] == year)
            ]
        # One mean value per country (single year or post-2010 average)
        country_vals = ind_data.groupby("country_code")["value"].mean().dropna()
        if country_vals.empty:
            continue

        # Use custom rank_fn if provided, otherwise default to directional_percentile_rank
        _rank = rank_fn or directional_percentile_rank

        for cc, val in country_vals.items():
            pr = _rank(country_vals, val, direction)
            records.append({
                "country_code":    cc,
                "indicator_short": indicator,
                "year":            year,
                "value":           val,
                "percentile_rank": pr,
            })

    return pd.DataFrame(records)
