"""
analysis.py
===========
Layer 3 – Main analysis function.

Single entry point
------------------
    preprocess_data(data, ref, country_code, benchmark)

Returns a dict of four DataFrames that replicate the four Excel output sheets,
computed entirely from the 'Data' and 'Ref' sheets:

    "tables"
        Replicates the 'Tables' tab.
        One row per indicator with the country's raw value and the mean raw
        value of all countries in the benchmark group.
        Year window: country-specific best year (or post-2010 average if flagged).

        Columns: sector, indicator_short, indicator_full,
                 best_year, country_value, group_mean_value

    "bar_chart"
        Replicates the 'Bar Chart_Global' tab.
        One row per indicator with the country's percentile rank and the mean
        percentile rank for each income group (HIC/LMC/UMC/LIC) and the
        selected country's own region, computed at the global best year (year
        with most country coverage).  The "Not classified" (INX) income group
        is intentionally excluded.

        Columns: sector, indicator_short, indicator_full, global_best_year,
                 country_pr,
                 mean_pr_HIC, mean_pr_LMC, mean_pr_UMC, mean_pr_LIC,
                 mean_pr_<region_abbrev>  (e.g. mean_pr_LCN, mean_pr_EAP …)

        Also returned under key "bar_chart_sector_means":
        sector-level means of the PR columns (× 100 scale).

    "graphs"
        Replicates the 'Data for Graphs (R)' tab.
        One row per indicator: benchmarking score and world percentile rank.
        Year window: country-specific best year (or post-2010 average if flagged).

        Columns: sector, indicator_full, indicator_short,
                 benchmarking_score, percentile_rank

Additional helpers
------------------
    get_available_countries / indicators / regions / income_groups
"""

from __future__ import annotations

import warnings

import numpy as np
import pandas as pd

from src.data_inputs import (
    ALL_INDICATORS,
    INCOME_GROUP_ABBREV,
    INDICATOR_DIRECTION,
    INDICATOR_FULLNAME,
    INDICATOR_SECTOR,
    INDICATOR_SUBCATEGORY,
    REGION_ABBREV,
    REGION_FULL_TO_ABBREV,
    UNCLASSIFIED_INCOME_GROUP_CODE,
    VALID_BENCHMARK_TYPES,
)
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
    group_mean_percentile,
)


# Sentinel used to group indicators with no sub_category into one implicit group
# so the sub-category weighted mean treats them as a single equal-weight bucket.
_UNGROUPED = "__ungrouped__"


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def get_available_countries(data: pd.DataFrame) -> list[str]:
    return sorted(data["country_code"].dropna().unique().tolist())

def get_available_indicators(data: pd.DataFrame) -> list[str]:
    return sorted(data["indicator_short"].dropna().unique().tolist())

def get_available_regions(data: pd.DataFrame) -> list[str]:
    return sorted(data["region"].dropna().unique().tolist())

def get_available_income_groups(data: pd.DataFrame) -> list[str]:
    return sorted(data["income_group"].dropna().unique().tolist())


# ---------------------------------------------------------------------------
# Internal: resolve country value and comparison pool for one indicator
# ---------------------------------------------------------------------------

def _resolve_country_window(
    data: pd.DataFrame,
    country_code: str,
    indicator: str,
    country_year: int | str | None,
) -> tuple[float | None, pd.DataFrame]:
    """
    Return (country_value, ind_pool_df) for the given indicator.

    When country_year == YEAR_SENTINEL, both the country value and the comparison
    pool are built from per-country post-2010 averages (matching Excel logic).
    Otherwise a single-year slice is used.

    ind_pool_df has columns: country_code, value, region, income_group.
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
            value        = ("value",        "mean"),
            region       = ("region",        "first"),
            income_group = ("income_group",  "first"),
        )
        .reset_index()
        .dropna(subset=["value"])
    )
    country_rows = pool_df[pool_df["country_code"] == country_code]["value"]
    country_val  = float(country_rows.iloc[0]) if not country_rows.empty else None
    return country_val, pool_df


# ---------------------------------------------------------------------------
# DataFrame helper
# ---------------------------------------------------------------------------

def _to_df(rows: list[dict], sort_cols: list[str]) -> pd.DataFrame:
    """Convert a list of row dicts to a sorted DataFrame."""
    if not rows:
        return pd.DataFrame()
    return (
        pd.DataFrame(rows)
        .sort_values(sort_cols)
        .reset_index(drop=True)
    )


# ---------------------------------------------------------------------------
# Validation and classification
# ---------------------------------------------------------------------------

def _validate_and_classify(
    data: pd.DataFrame,
    ref: pd.DataFrame,
    country_code: str,
    benchmark: str,
    indicators: list[str] | None,
) -> tuple[str, str, str, str, str, list[str]]:
    """
    Validate inputs and resolve the classification context for one analysis run.

    Returns
    -------
    (bench_col, bench_label, region, income_group, region_abbrev, indicators)

    Raises ValueError if benchmark is invalid, country not found, or
    explicit indicators are not in the data.
    """
    if benchmark not in VALID_BENCHMARK_TYPES:
        raise ValueError(
            f"benchmark must be one of {VALID_BENCHMARK_TYPES}, got '{benchmark}'"
        )

    if ref[ref["country_code"] == country_code].empty:
        raise ValueError(f"Country '{country_code}' not found in reference table.")

    classification = get_country_classification(ref, country_code)
    region = classification["region"]
    income_group = classification["income_group"]
    region_abbrev = REGION_FULL_TO_ABBREV.get(region)
    if region_abbrev is None:
        warnings.warn(
            f"Region '{region}' for country '{country_code}' is not in "
            "REGION_FULL_TO_ABBREV; region group mean columns will be absent.",
            UserWarning,
            stacklevel=3,
        )
        region_abbrev = "REGION"

    if benchmark == "region":
        bench_col = "region"
        bench_label = region
    else:
        bench_col = "income_group"
        bench_label = income_group

    if bench_label is None:
        raise ValueError(
            f"Country '{country_code}' has no {bench_col} classification in the reference table."
        )

    # Only process indicators that appear in the data
    available = set(data["indicator_short"].unique())
    if indicators is None:
        indicators = [i for i in ALL_INDICATORS if i in available]
    else:
        missing = set(indicators) - available
        if missing:
            raise ValueError(f"Indicators not found in data: {missing}")

    return bench_col, bench_label, region, income_group, region_abbrev, indicators


# ---------------------------------------------------------------------------
# Per-indicator row builders
# ---------------------------------------------------------------------------

def _build_tables_row(
    pool_df: pd.DataFrame,
    country_val: float | None,
    bench_col: str,
    bench_label: str,
    sector: str,
    indicator: str,
    full_name: str,
    best_year_label: int | str,
) -> dict | None:
    """
    Build one Tables row: country value vs benchmark group mean.

    Returns a dict suitable for DataFrame construction, or None if
    country_val is None or pool_df is empty.
    """
    if country_val is None or pool_df.empty:
        return None

    group_vals = pool_df.loc[
        pool_df[bench_col] == bench_label, "value"
    ].dropna()
    group_mean_raw = float(group_vals.mean()) if not group_vals.empty else None

    return {
        "sector": sector,
        "indicator_short": indicator,
        "indicator_full": full_name,
        "best_year": best_year_label,
        "country_value": round(country_val, 6),
        "group_mean_value": round(group_mean_raw, 6) if group_mean_raw is not None else None,
    }


def _build_bar_chart_row(
    data: pd.DataFrame,
    pr_table_country: pd.DataFrame,
    country_code: str,
    indicator: str,
    country_year: int | str | None,
    direction: str,
    sector: str,
    full_name: str,
    region: str,
    region_abbrev: str,
) -> dict | None:
    """
    Build one Bar Chart row: country PR and group-mean PRs.

    Mirrors Excel's Bar Chart_Global sheet, which pulls PRs from
    Master2_Max_County_Year — a matrix built at the focal country's own best
    year for each indicator (not the global best year).  All countries are
    ranked at that same year, so country_pr and the group means are on a
    consistent basis.

    Group mean PRs are computed by averaging the raw values within each group
    and then ranking that average against the full global distribution.

    Returns a dict suitable for DataFrame construction, or None if
    country_year is None or no PR data exists for this indicator.
    """
    if country_year is None:
        return None

    pr_country_slice = pr_table_country[
        pr_table_country["indicator_short"] == indicator
    ]
    if pr_country_slice.empty:
        return None

    # Country's own PR at its best year.
    # Normalise NaN rank to None for consistent downstream handling.
    country_pr_row = pr_country_slice[
        pr_country_slice["country_code"] == country_code
    ]
    if not country_pr_row.empty:
        _raw_pr = float(country_pr_row.iloc[0]["percentile_rank"])
        country_pr = None if np.isnan(_raw_pr) else _raw_pr
    else:
        country_pr = None

    # Attach group labels for averaging.
    # drop_duplicates(subset) ensures one row per country_code so the join
    # does not create Cartesian product rows when raw data has duplicates.
    # When country_year is YEAR_SENTINEL, use all post-2010 data (matching
    # the pool used by build_percentile_rank_table for this indicator).
    if country_year == YEAR_SENTINEL:
        ind_year_data = data[
            (data["indicator_short"] == indicator)
            & (data["year"] > MIN_YEAR_CUTOFF)
        ]
    else:
        ind_year_data = data[
            (data["indicator_short"] == indicator)
            & (data["year"] == country_year)
        ]
    pr_with_groups = pr_country_slice.set_index("country_code").join(
        ind_year_data[["country_code", "income_group", "region"]]
        .drop_duplicates(subset=["country_code"])
        .set_index("country_code"),
        how="left",
    )

    # Mean PR per income group (0–1 scale):
    # average raw values within group → rank that average against full distribution.
    # INX (Not classified) is excluded — it is not a meaningful peer set.
    group_pr_cols = {}
    for abbrev, label in INCOME_GROUP_ABBREV.items():
        if abbrev == UNCLASSIFIED_INCOME_GROUP_CODE:
            continue
        mean_pr = group_mean_percentile(
            pr_with_groups["value"],
            pr_with_groups["income_group"],
            label,
            direction,
        )
        group_pr_cols[f"mean_pr_{abbrev}"] = (
            round(mean_pr, 6) if mean_pr is not None else None
        )

    # Selected country's region mean PR (0–1 scale)
    region_mean = group_mean_percentile(
        pr_with_groups["value"],
        pr_with_groups["region"],
        region,
        direction,
    )
    group_pr_cols[f"mean_pr_{region_abbrev}"] = (
        round(region_mean, 6) if region_mean is not None else None
    )

    return {
        "sector": sector,
        "indicator_short": indicator,
        "indicator_full": full_name,
        "global_best_year": country_year,
        "country_pr": round(country_pr, 6) if country_pr is not None else None,
        **group_pr_cols,
    }


def _build_graphs_row(
    pool_df: pd.DataFrame,
    country_val: float | None,
    bench_col: str,
    bench_label: str,
    direction: str,
    sector: str,
    indicator: str,
    full_name: str,
) -> dict | None:
    """
    Build one Graphs row: percentile rank vs world and benchmarking score.

    Returns a dict suitable for DataFrame construction, or None if
    country_val is None or pool_df is empty.
    """
    if country_val is None or pool_df.empty:
        return None

    all_vals = pool_df["value"]

    # PR vs world (0–100 scale)
    pr_world = directional_percentile_rank(all_vals, country_val, direction)
    pr_world_pct = round(pr_world * 100, 1) if not np.isnan(pr_world) else None

    # Benchmark group best value
    group_vals = pool_df.loc[
        pool_df[bench_col] == bench_label, "value"
    ].dropna()
    if group_vals.empty:
        bench_best = None
    else:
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
    if bench_best is not None:
        world_worst_corr = compute_world_worst_corrected(
            world_worst_raw, bench_best, country_val, direction
        )
    else:
        world_worst_corr = world_worst_raw

    # Benchmarking score
    b_score = (
        benchmarking_score(country_val, bench_best, world_worst_corr, direction)
        if bench_best is not None else np.nan
    )

    return {
        "sector": sector,
        "indicator_full": full_name,
        "indicator_short": indicator,
        "direction": direction,
        "benchmarking_score": b_score,
        "percentile_rank": pr_world_pct,
    }


# ---------------------------------------------------------------------------
# Sector-level aggregation
# ---------------------------------------------------------------------------

def _build_sector_means(
    df_bar: pd.DataFrame,
    region_abbrev: str,
    aggregation_exclusions: set[str],
) -> pd.DataFrame:
    """
    Compute sector-level mean percentile ranks from per-indicator bar chart rows.

    Sub-categories (from INDICATOR_SUBCATEGORY) are weighted equally regardless
    of how many indicators each contains: the mean is first computed within each
    sub-category, then those sub-category means are averaged. Indicators whose
    sub_category is None are grouped together as a single implicit sub-category.
    Sub-categories that have no valid (non-NaN) values for a column are skipped
    for that column so they do not suppress valid data.

    Excluded indicators (aggregation_exclusions) are filtered out before any
    averaging. Values are scaled to 0-100.

    Returns a DataFrame sorted by sector, or an empty DataFrame if df_bar is empty.
    """
    if df_bar.empty:
        return pd.DataFrame()

    bar_pr_cols = [
        "mean_pr_HIC", "mean_pr_LMC", "mean_pr_UMC",
        "mean_pr_LIC", f"mean_pr_{region_abbrev}", "country_pr",
    ]
    sector_mean_rows = []

    for sect, grp in df_bar.groupby("sector"):
        grp_included = grp[~grp["indicator_short"].isin(aggregation_exclusions)].copy()
        if grp_included.empty:
            continue

        # Map each indicator to its sub-category; None → _UNGROUPED so all
        # None indicators share one implicit group (backward-compatible behaviour).
        grp_included["sub_category"] = (
            grp_included["indicator_short"]
            .map(INDICATOR_SUBCATEGORY)
            .fillna(_UNGROUPED)
        )

        row = {"sector": sect}
        for col in bar_pr_cols:
            if col in grp_included.columns:
                sub_means = []
                for _, sub_grp in grp_included.groupby("sub_category"):
                    vals = pd.to_numeric(sub_grp[col], errors="coerce").dropna()
                    if not vals.empty:
                        sub_means.append(float(vals.mean()))
                row[col] = round(float(np.mean(sub_means) * 100), 2) if sub_means else None
        sector_mean_rows.append(row)

    return _to_df(sector_mean_rows, ["sector"])


# ---------------------------------------------------------------------------
# Main analysis function
# ---------------------------------------------------------------------------

def preprocess_data(
    data: pd.DataFrame,
    ref: pd.DataFrame,
    country_code: str,
    benchmark: str = "income_group",
    indicators: list[str] | None = None,
    aggregation_exclusions: set[str] | None = None,
) -> dict[str, pd.DataFrame]:
    """
    Run the full GRID analysis for one country and return all three output tables.

    Parameters
    ----------
    data                    : tidy DataFrame from load_raw_data()
    ref                     : reference DataFrame from load_country_reference()
    country_code            : ISO-3 code of the focal country (e.g. "PER")
    benchmark               : "income_group" (default) or "region"
    aggregation_exclusions  : set of indicator short_names to exclude from
                              sector-level aggregate means (bar_chart_sector_means)
                              while still including them in per-indicator outputs.
                              Load from aggregation_exclusions.yaml via
                              load_aggregation_exclusions().

    Returns
    -------
    dict with keys:
        "tables"                 → DataFrame (replicates 'Tables' tab)
        "bar_chart"              → DataFrame (replicates 'Bar Chart_Global' tab)
        "bar_chart_sector_means" → DataFrame (sector-level mean PR rows)
        "graphs"                 → DataFrame (replicates 'Data for Graphs (R)' tab)
    """
    # ── Step 1: Validate inputs and resolve classification ────────────────
    bench_col, bench_label, region, income_group, region_abbrev, indicators = (
        _validate_and_classify(data, ref, country_code, benchmark, indicators)
    )

    # ── Step 2: Best years ─────────────────────────────────────────────────
    country_best_years = {
        ind: get_best_year_for_indicator(data, ind, country_code)
        for ind in indicators
    }
    # ── Step 3: Country-best-year PR table (for Bar Chart) ─────────────────
    # Excel's Bar Chart_Global pulls PRs from Master2_Max_County_Year, which
    # uses the focal country's own best year per indicator (not the global
    # best year). All countries' values are fetched at the focal country's
    # year, then ranked globally, so both country_pr and group means are
    # computed on a consistent year basis.
    pr_table_country = build_percentile_rank_table(
        data, country_best_years, INDICATOR_DIRECTION
    )

    # ── Step 4: Build the three output tables ──────────────────────────────
    tables_rows    = []
    bar_chart_rows = []
    graphs_rows    = []

    for indicator in indicators:
        direction = INDICATOR_DIRECTION.get(indicator)
        if direction is None:
            warnings.warn(
                f"No direction found for indicator '{indicator}'; "
                "defaulting to 'higher_is_better'.",
                UserWarning,
                stacklevel=2,
            )
            direction = "higher_is_better"
        full_name = INDICATOR_FULLNAME.get(indicator, indicator)
        sector    = INDICATOR_SECTOR.get(indicator, "")

        country_year = country_best_years[indicator]

        country_val, pool_df = _resolve_country_window(
            data, country_code, indicator, country_year
        )
        best_year_label = country_year

        row = _build_tables_row(
            pool_df, country_val, bench_col, bench_label,
            sector, indicator, full_name, best_year_label,
        )
        if row is not None:
            tables_rows.append(row)

        row = _build_bar_chart_row(
            data, pr_table_country, country_code, indicator,
            country_year, direction, sector, full_name, region, region_abbrev,
        )
        if row is not None:
            bar_chart_rows.append(row)

        row = _build_graphs_row(
            pool_df, country_val, bench_col, bench_label,
            direction, sector, indicator, full_name,
        )
        if row is not None:
            graphs_rows.append(row)

    # ── Step 5: Assemble and sort DataFrames ───────────────────────────────
    df_tables = _to_df(tables_rows, ["sector", "indicator_short"])
    df_bar    = _to_df(bar_chart_rows, ["sector", "indicator_short"])
    df_graphs = _to_df(graphs_rows, ["sector", "indicator_full"])
    if not df_graphs.empty:
        df_graphs["sub_category"] = df_graphs["indicator_short"].map(INDICATOR_SUBCATEGORY)

    # ── Step 6: Sector-level aggregates ────────────────────────────────────
    df_bar_sector_means = _build_sector_means(
        df_bar, region_abbrev, aggregation_exclusions or set()
    )

    return {
        "tables":                 df_tables,
        "bar_chart":              df_bar,
        "bar_chart_sector_means": df_bar_sector_means,
        "graphs":                 df_graphs,
    }
