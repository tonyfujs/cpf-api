"""
analysis.py
===========
Layer 3 – Main analysis function.

Single entry point
------------------
    preprocess_data(data, ref, country_code, benchmark)

Returns a dict of three DataFrames that replicate the three Excel output sheets,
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
        percentile rank for each income group (HIC/LMI/UMI/LIC) and the
        selected country's own region, computed at the global best year (year
        with most country coverage).

        Columns: sector, indicator_short, indicator_full, global_best_year,
                 country_pr,
                 mean_pr_HIC, mean_pr_LMI, mean_pr_UMI, mean_pr_LIC,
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

import numpy as np
import pandas as pd

from src.data_inputs import (
    ALL_INDICATORS,
    INCOME_GROUP_ABBREV,
    INDICATOR_DIRECTION,
    INDICATOR_FULLNAME,
    INDICATOR_SECTOR,
    REGION_ABBREV,
    REGION_FULL_TO_ABBREV,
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
    get_global_best_year,
    group_mean_percentile,
)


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
        # Pool = every country's average of its post-2010 observations
        post2010 = data[
            (data["indicator_short"] == indicator)
            & (data["year"] > MIN_YEAR_CUTOFF)
        ]
        pool_df = (
            post2010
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

    else:
        # Single year
        ind_yr = data[
            (data["indicator_short"] == indicator)
            & (data["year"] == country_year)
        ]
        pool_df = (
            ind_yr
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
    if benchmark not in VALID_BENCHMARK_TYPES:
        raise ValueError(
            f"benchmark must be one of {VALID_BENCHMARK_TYPES}, got '{benchmark}'"
        )

    # ── Step 1: Country classification ─────────────────────────────────────
    classification = get_country_classification(ref, country_code)
    region         = classification["region"]
    income_group   = classification["income_group"]
    region_abbrev  = REGION_FULL_TO_ABBREV.get(region, "REGION")

    if benchmark == "region":
        bench_col   = "region"
        bench_label = region
    else:
        bench_col   = "income_group"
        bench_label = income_group

    if bench_label is None:
        raise ValueError(f"Country '{country_code}' not found in reference table.")

    # Only process indicators that appear in the data
    available = set(data["indicator_short"].unique())
    if indicators is None:
        indicators = [i for i in ALL_INDICATORS if i in available]
    else:
        missing = set(indicators) - available
        if missing:
            raise ValueError(f"Indicators not found in data: {missing}")
        indicators = [i for i in indicators if i in available]  # preserves order

    # ── Step 2: Best years ─────────────────────────────────────────────────
    # country_best_years → Tables and Data for Graphs
    # global_best_years  → Bar Chart_Global group mean PRs
    country_best_years = {
        ind: get_best_year_for_indicator(data, ind, country_code)
        for ind in indicators
    }
    global_best_years = {
        ind: get_global_best_year(data, ind)
        for ind in indicators
    }

    # ── Step 3: Global-best-year PR table (for Bar Chart) ──────────────────
    pr_table_global = build_percentile_rank_table(
        data, global_best_years, INDICATOR_DIRECTION
    )

    # ── Step 4: Build the three output tables ──────────────────────────────
    tables_rows    = []
    bar_chart_rows = []
    graphs_rows    = []

    for indicator in indicators:
        direction = INDICATOR_DIRECTION.get(indicator, "higher_is_better")
        full_name = INDICATOR_FULLNAME.get(indicator, indicator)
        sector    = INDICATOR_SECTOR.get(indicator, "")

        country_year = country_best_years[indicator]
        global_year  = global_best_years[indicator]

        # ── Resolve country value + comparison pool (Tables & Graphs) ──────
        country_val, pool_df = _resolve_country_window(
            data, country_code, indicator, country_year
        )
        best_year_label = YEAR_SENTINEL if country_year == YEAR_SENTINEL else country_year

        # ── Tables ─────────────────────────────────────────────────────────
        if country_val is not None and not pool_df.empty:
            group_vals = pool_df.loc[
                pool_df[bench_col] == bench_label, "value"
            ].dropna()
            group_mean_raw = float(group_vals.mean()) if not group_vals.empty else None

            tables_rows.append({
                "sector":           sector,
                "indicator_short":  indicator,
                "indicator_full":   full_name,
                "best_year":        best_year_label,
                "country_value":    round(country_val, 6),
                "group_mean_value": round(group_mean_raw, 6) if group_mean_raw is not None else None,
            })

        # ── Bar Chart ──────────────────────────────────────────────────────
        if global_year is not None:
            pr_global_slice = pr_table_global[
                pr_table_global["indicator_short"] == indicator
            ]

            if not pr_global_slice.empty:
                # Country's own PR at global best year
                country_pr_row = pr_global_slice[
                    pr_global_slice["country_code"] == country_code
                ]
                country_pr = (
                    float(country_pr_row.iloc[0]["percentile_rank"])
                    if not country_pr_row.empty else None
                )

                # Attach group labels for averaging
                ind_global_data = data[
                    (data["indicator_short"] == indicator)
                    & (data["year"]          == global_year)
                ]
                pr_with_groups = pr_global_slice.set_index("country_code").join(
                    ind_global_data[["country_code", "income_group", "region"]]
                    .drop_duplicates()
                    .set_index("country_code"),
                    how="left",
                )

                # Mean PR per income group (0–1 scale)
                group_pr_cols = {}
                for abbrev, label in INCOME_GROUP_ABBREV.items():
                    mean_pr = group_mean_percentile(
                        pr_with_groups["percentile_rank"],
                        pr_with_groups["income_group"],
                        label,
                    )
                    group_pr_cols[f"mean_pr_{abbrev}"] = (
                        round(mean_pr, 6) if mean_pr is not None else None
                    )

                # Selected country's region mean PR (0–1 scale)
                region_mean = group_mean_percentile(
                    pr_with_groups["percentile_rank"],
                    pr_with_groups["region"],
                    region,
                )
                group_pr_cols[f"mean_pr_{region_abbrev}"] = (
                    round(region_mean, 6) if region_mean is not None else None
                )

                bar_chart_rows.append({
                    "sector":           sector,
                    "indicator_short":  indicator,
                    "indicator_full":   full_name,
                    "global_best_year": global_year,
                    "country_pr":       round(country_pr, 6) if country_pr is not None else None,
                    **group_pr_cols,
                })

        # ── Data for Graphs ────────────────────────────────────────────────
        if country_val is not None and not pool_df.empty:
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

            graphs_rows.append({
                "sector":             sector,
                "indicator_full":     full_name,
                "indicator_short":    indicator,
                "direction":          direction,
                "benchmarking_score": b_score,
                "percentile_rank":    pr_world_pct,
            })

    # ── Assemble and sort DataFrames ───────────────────────────────────────
    def _to_df(rows, sort_cols):
        if not rows:
            return pd.DataFrame()
        return (
            pd.DataFrame(rows)
            .sort_values(sort_cols)
            .reset_index(drop=True)
        )

    df_tables    = _to_df(tables_rows,    ["sector", "indicator_short"])
    df_graphs    = _to_df(graphs_rows,    ["sector", "indicator_full"])
    df_bar = _to_df(bar_chart_rows, ["sector", "indicator_short"])

    # Sector-level mean rows for bar chart (values × 100 scale for readability)
    # Excluded indicators are filtered out only from the sector-level aggregates
    _agg_excluded = aggregation_exclusions or set()
    bar_pr_cols = ["mean_pr_HIC", "mean_pr_LMI", "mean_pr_UMI",
                   "mean_pr_LIC", f"mean_pr_{region_abbrev}", "country_pr"]
    sector_mean_rows = []
    if not df_bar.empty:
        for sect, grp in df_bar.groupby("sector"):
            # Filter out excluded indicators for this sector's mean calculation
            grp_included = grp[~grp["indicator_short"].isin(_agg_excluded)]
            if grp_included.empty:
                continue
            row = {"sector": sect}
            for col in bar_pr_cols:
                if col in grp_included.columns:
                    vals = pd.to_numeric(grp_included[col], errors="coerce").dropna()
                    row[col] = round(float(vals.mean() * 100), 2) if not vals.empty else None
            sector_mean_rows.append(row)

    df_bar_sector_means = _to_df(sector_mean_rows, ["sector"])

    return {
        "tables":                df_tables,
        "bar_chart":             df_bar,
        "bar_chart_sector_means": df_bar_sector_means,
        "graphs":                df_graphs,
    }
