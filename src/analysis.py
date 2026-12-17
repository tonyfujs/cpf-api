"""
analysis.py
===========
Layer 3 – orchestration function.

Single entry point
------------------
    preprocess_data(data, ref, country_code, indicators,
                    indicator_metadata, aggregation_exclusions)

Returns a dict of five DataFrames:
    "values"                     — country value + group and world means at country best year
    "percentile_rank"            — global PR + group-mean PRs at country best year
    "percentile_rank_sector_mean"— sub-category-weighted sector means of PR columns (0-100)
    "distance"                   — benchmarking scores (income_group + region)
    "peer_values"                — every country's value and PR at country best year
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from src.data_inputs import (
    UNCLASSIFIED_INCOME_GROUP_CODE,
)
from src.utils import (
    MIN_YEAR_CUTOFF,
    YEAR_SENTINEL,
    build_percentile_rank_table,
    get_best_year_for_indicator,
    get_country_classification,
)
from src.benchmarking import (
    classify_relative_performance,
    compute_all_group_mean_percentiles,
    compute_benchmark_score,
    resolve_country_window,
)


# ---------------------------------------------------------------------------
# Helpers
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


def _build_sector_means(
    df_pr: pd.DataFrame,
    region_code: str,
    income_group_code: str,
    aggregation_exclusions: set[str],
) -> pd.DataFrame:
    """
    Sub-category-weighted sector means of PR columns, scaled to 0-100.

    Within each sector, indicators are grouped by sub_category. The mean PR
    is computed within each sub-category, then those sub-category means are
    averaged to produce the sector mean. Indicators in aggregation_exclusions
    are dropped before averaging. Sub-categories with no valid data for a
    column are skipped for that column.

    Adds ``income_group`` (3-letter code) and ``country_relative_performance``
    columns to the output.
    """
    if df_pr.empty:
        return pd.DataFrame()

    pr_cols = [
        "mean_pr_HIC", "mean_pr_LMC", "mean_pr_UMC",
        "mean_pr_LIC", f"mean_pr_{region_code}", "country_pr",
    ]

    sector_rows: list[dict] = []

    for sect, grp in df_pr.groupby("sector"):
        grp_included = grp[~grp["indicator_short"].isin(aggregation_exclusions)].copy()
        if grp_included.empty:
            continue

        # Use sub_category from the PR DataFrame (already populated)
        grp_included["sub_category"] = grp_included["sub_category"].fillna("__ungrouped__")

        row: dict = {"sector": sect}
        for col in pr_cols:
            if col not in grp_included.columns:
                continue
            sub_means: list[float] = []
            for _, sub_grp in grp_included.groupby("sub_category"):
                vals = pd.to_numeric(sub_grp[col], errors="coerce").dropna()
                if not vals.empty:
                    sub_means.append(float(vals.mean()))
            row[col] = round(float(np.mean(sub_means) * 100), 2) if sub_means else None

        row["income_group"] = income_group_code
        row["country_relative_performance"] = classify_relative_performance(
            row.get("country_pr"),
            row.get(f"mean_pr_{region_code}"),
            row.get(f"mean_pr_{income_group_code}"),
        )

        sector_rows.append(row)

    df = _to_df(sector_rows, ["sector"])
    leading = ["sector", "income_group", "country_relative_performance"]
    return df[leading + [c for c in df.columns if c not in leading]]


# ---------------------------------------------------------------------------
# Main orchestration
# ---------------------------------------------------------------------------

def preprocess_data(
    data: pd.DataFrame,
    ref: pd.DataFrame,
    country_code: str,
    indicators: list[str],
    indicator_metadata: dict[str, dict],
    aggregation_exclusions: set[str],
) -> dict[str, pd.DataFrame]:
    """
    Run the full analysis for one country.

    Returns dict with keys: "values", "percentile_rank",
    "percentile_rank_sector_mean", "distance", "peer_values".
    """

    # ── Step 0: Validate indicators exist in data ─────────────────────────
    available = set(data["indicator_short"].unique())
    missing = set(indicators) - available
    if missing:
        raise ValueError(f"Indicators not found in data: {missing}")

    # ── Step 1: Classification ─────────────────────────────────────────────
    classification = get_country_classification(ref, country_code)
    region_code = classification["region_code"]
    income_group_code = classification["income_group_code"]

    # ── Step 2: Build "values" ─────────────────────────────────────────────
    values_rows: list[dict] = []
    # Cache per indicator for reuse in Step 5
    cache: dict[str, tuple[float | None, pd.DataFrame, int | str | None]] = {}

    for ind in indicators:
        meta = indicator_metadata[ind]
        country_best_year = get_best_year_for_indicator(
            data, ind, country_code, most_recent=meta.get("most_recent", False),
        )
        country_val, pool_df = resolve_country_window(
            data, country_code, ind, country_best_year,
        )
        cache[ind] = (country_val, pool_df, country_best_year)

        # Group mean for income_group. INX (Not classified) is never used as
        # a peer set, so when the focal country is INX the field is None.
        if income_group_code == UNCLASSIFIED_INCOME_GROUP_CODE:
            group_mean_ig = None
        elif not pool_df.empty:
            ig_vals = pool_df.loc[
                pool_df["income_group_code"] == income_group_code, "value"
            ].dropna()
            group_mean_ig = round(float(ig_vals.mean()), 6) if not ig_vals.empty else None
        else:
            group_mean_ig = None

        # Group mean for region
        if not pool_df.empty:
            reg_vals = pool_df.loc[
                pool_df["region_code"] == region_code, "value"
            ].dropna()
            group_mean_reg = round(float(reg_vals.mean()), 6) if not reg_vals.empty else None
        else:
            group_mean_reg = None

        # World mean: every country in the pool, whatever its classification
        group_mean_world = (
            round(float(pool_df["value"].mean()), 6) if not pool_df.empty else None
        )

        values_rows.append({
            "sector": meta["sector"],
            "indicator_short": ind,
            "indicator_full": meta["full_name"],
            "label": meta.get("label"),
            "direction": meta["direction"],
            "country_best_year": country_best_year,
            "country_value": round(country_val, 6) if country_val is not None else None,
            "group_mean_income_group": group_mean_ig,
            "group_mean_region": group_mean_reg,
            "group_mean_world": group_mean_world,
        })

    # ── Step 3: Build "percentile_rank" ────────────────────────────────────
    # Use the focal country's best year per indicator (not the global best
    # year).  Each country is ranked at the focal country's year so both
    # country_pr and group means share a consistent year basis.
    country_best_years = {
        ind: cache[ind][2] for ind in indicators
    }
    # Direction lookup derived from the passed-in metadata (no module global).
    indicator_directions = {
        ind: indicator_metadata[ind]["direction"] for ind in indicators
    }
    pr_table = build_percentile_rank_table(
        data, country_best_years, indicator_directions,
    )

    pr_rows: list[dict] = []
    for ind in indicators:
        meta = indicator_metadata[ind]
        cby = country_best_years.get(ind)
        if cby is None:
            continue

        # Extract country's PR from PR table
        ind_slice = pr_table[pr_table["indicator_short"] == ind]
        country_pr_rows = ind_slice[ind_slice["country_code"] == country_code]
        if not country_pr_rows.empty:
            raw_pr = float(country_pr_rows.iloc[0]["percentile_rank"])
            country_pr = None if np.isnan(raw_pr) else raw_pr
        else:
            country_pr = None

        # Join PR table slice with group labels from raw data.
        # When cby is YEAR_SENTINEL, use all post-2010 data (matching
        # the pool used by build_percentile_rank_table for this indicator).
        if cby == YEAR_SENTINEL:
            ind_year_data = data[
                (data["indicator_short"] == ind)
                & (data["year"] > MIN_YEAR_CUTOFF)
            ]
        else:
            ind_year_data = data[
                (data["indicator_short"] == ind) & (data["year"] == cby)
            ]
        pr_with_groups = ind_slice.set_index("country_code").join(
            ind_year_data[["country_code", "income_group_code", "region_code"]]
            .drop_duplicates(subset=["country_code"])
            .set_index("country_code"),
            how="left",
        )

        # Compute group-mean PRs
        group_prs = compute_all_group_mean_percentiles(
            pr_with_groups["value"],
            pr_with_groups[["income_group_code", "region_code"]],
            meta["direction"],
            region_code,
        )
        # Round group PR values
        group_prs_rounded = {
            k: (round(v, 6) if v is not None else None)
            for k, v in group_prs.items()
        }

        pr_rows.append({
            "sector": meta["sector"],
            "indicator_short": ind,
            "indicator_full": meta["full_name"],
            "label": meta.get("label"),
            "direction": meta["direction"],
            "sub_category": meta.get("sub_category"),
            "country_best_year": cby,
            "country_pr": round(country_pr, 6) if country_pr is not None else None,
            **group_prs_rounded,
        })

    # ── Step 4: Build "percentile_rank_sector_mean" ────────────────────────
    df_pr = _to_df(pr_rows, ["sector", "indicator_short"])
    df_sector_means = _build_sector_means(
        df_pr, region_code, income_group_code, aggregation_exclusions
    )

    # ── Step 5: Build "distance" ───────────────────────────────────────────
    distance_rows: list[dict] = []
    for ind in indicators:
        meta = indicator_metadata[ind]
        country_val, pool_df, _ = cache[ind]

        for bench_type in ["income_group", "region"]:
            if bench_type == "income_group":
                # INX (Not classified) is never used as a peer set: emit the
                # row with score=None to keep the schema uniform across countries.
                if income_group_code == UNCLASSIFIED_INCOME_GROUP_CODE:
                    score = None
                else:
                    score = compute_benchmark_score(
                        pool_df, country_val, "income_group_code", income_group_code, meta["direction"],
                    )
            else:
                score = compute_benchmark_score(
                    pool_df, country_val, "region_code", region_code, meta["direction"],
                )

            distance_rows.append({
                "sector": meta["sector"],
                "indicator_short": ind,
                "indicator_full": meta["full_name"],
                "label": meta.get("label"),
                "direction": meta["direction"],
                "sub_category": meta.get("sub_category"),
                "benchmark_type": bench_type,
                "benchmark_score": score,
            })

    # ── Step 6: Build "peer_values" ────────────────────────────────────────
    # The pool behind the means and ranks above: one row per indicator and
    # country, at the focal country's best year. Indicators the focal country
    # has no best year for are left out.
    peer_frames: list[pd.DataFrame] = []
    for ind in indicators:
        _, pool_df, cby = cache[ind]
        if cby is None or pool_df.empty:
            continue
        ranks = pr_table.loc[
            pr_table["indicator_short"] == ind, ["country_code", "percentile_rank"]
        ]
        peer_frames.append(
            pool_df.merge(ranks, on="country_code", how="left")
            .assign(indicator_short=ind)
        )

    if peer_frames:
        df_peers = (
            pd.concat(peer_frames, ignore_index=True)[[
                "indicator_short", "country_code", "value", "percentile_rank",
                "region_code", "income_group_code",
            ]]
            .round({"value": 6, "percentile_rank": 6})
            .sort_values(["indicator_short", "country_code"])
            .reset_index(drop=True)
        )
    else:
        df_peers = pd.DataFrame()

    # ── Assemble results ──────────────────────────────────────────────────
    df_values = _to_df(values_rows, ["sector", "indicator_short"])
    df_distance = _to_df(distance_rows, ["sector", "indicator_short", "benchmark_type"])

    return {
        "values": df_values,
        "percentile_rank": df_pr,
        "percentile_rank_sector_mean": df_sector_means,
        "distance": df_distance,
        "peer_values": df_peers,
    }
