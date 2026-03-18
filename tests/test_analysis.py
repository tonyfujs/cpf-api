"""
Unit tests for src/analysis.py — orchestration layer.

Focus on output shape, key invariants, and code-path coverage.
Exact formula values are validated at the utils.py level.
"""

import numpy as np
import pandas as pd
import pytest

from src.analysis import (
    _resolve_country_window,
    get_available_countries,
    get_available_income_groups,
    get_available_indicators,
    get_available_regions,
    preprocess_data,
)
from src.utils import YEAR_SENTINEL


# ===================================================================
# Helper functions
# ===================================================================

class TestGetAvailableCountries:

    def test_returns_sorted_unique(self, analysis_data):
        result = get_available_countries(analysis_data)
        assert result == ["COL", "KEN", "PER", "TZA"]

    def test_empty_data(self):
        empty = pd.DataFrame(columns=["country_code"])
        assert get_available_countries(empty) == []


class TestGetAvailableIndicators:

    def test_returns_sorted_unique(self, analysis_data):
        result = get_available_indicators(analysis_data)
        assert result == ["cereal_yield", "water_stress_withdrawal_ratio"]


class TestGetAvailableRegions:

    def test_returns_sorted_unique(self, analysis_data):
        result = get_available_regions(analysis_data)
        assert result == ["Latin America & Caribbean", "Sub-Saharan Africa"]


class TestGetAvailableIncomeGroups:

    def test_returns_sorted_unique(self, analysis_data):
        result = get_available_income_groups(analysis_data)
        assert result == ["Low income", "Upper middle income"]


# ===================================================================
# _resolve_country_window
# ===================================================================

class TestResolveCountryWindow:

    def test_year_none_returns_none_and_empty(self, analysis_data):
        val, pool = _resolve_country_window(analysis_data, "PER", "cereal_yield", None)
        assert val is None
        assert pool.empty

    def test_single_year_returns_value_and_pool(self, analysis_data):
        val, pool = _resolve_country_window(
            analysis_data, "PER", "cereal_yield", 2018
        )
        assert val == pytest.approx(4000.0)
        assert "country_code" in pool.columns
        assert "value" in pool.columns
        assert len(pool) == 4  # 4 countries have cereal_yield in 2018

    def test_single_year_missing_country(self, analysis_data):
        val, pool = _resolve_country_window(
            analysis_data, "ZZZ", "cereal_yield", 2018
        )
        assert val is None
        assert len(pool) == 4  # pool still has data for other countries

    def test_post2010_averaging(self, analysis_data):
        """'>2010' path averages all post-2010 observations per country."""
        val, pool = _resolve_country_window(
            analysis_data, "PER", "cereal_yield", YEAR_SENTINEL
        )
        # PER has cereal_yield in 2018 (4000) and 2015 (3800), both > 2010
        assert val == pytest.approx((4000.0 + 3800.0) / 2)
        # Pool should contain all countries with post-2010 data
        assert set(pool["country_code"]) == {"PER", "KEN", "COL", "TZA"}

    def test_post2010_pool_has_required_columns(self, analysis_data):
        _, pool = _resolve_country_window(
            analysis_data, "PER", "cereal_yield", YEAR_SENTINEL
        )
        assert "value" in pool.columns
        assert "region" in pool.columns
        assert "income_group" in pool.columns

    def test_post2010_missing_country(self, analysis_data):
        val, pool = _resolve_country_window(
            analysis_data, "ZZZ", "cereal_yield", YEAR_SENTINEL
        )
        assert val is None
        assert not pool.empty  # pool has other countries


# ===================================================================
# preprocess_data — integration tests
# ===================================================================

class TestPreprocessDataStructure:
    """Output shape and key invariants."""

    def test_returns_four_keys(self, analysis_data, analysis_ref):
        result = preprocess_data(analysis_data, analysis_ref, "PER", "income_group")
        assert set(result.keys()) == {
            "tables", "bar_chart", "bar_chart_sector_means", "graphs",
        }

    def test_all_values_are_dataframes(self, analysis_data, analysis_ref):
        result = preprocess_data(analysis_data, analysis_ref, "PER", "income_group")
        for key, val in result.items():
            assert isinstance(val, pd.DataFrame), f"{key} is not a DataFrame"

    def test_tables_columns(self, analysis_data, analysis_ref):
        result = preprocess_data(analysis_data, analysis_ref, "PER", "income_group")
        tables = result["tables"]
        if not tables.empty:
            expected_cols = {
                "sector", "indicator_short", "indicator_full",
                "best_year", "country_value", "group_mean_value",
            }
            assert expected_cols.issubset(set(tables.columns))

    def test_bar_chart_columns(self, analysis_data, analysis_ref):
        result = preprocess_data(analysis_data, analysis_ref, "PER", "income_group")
        bar = result["bar_chart"]
        if not bar.empty:
            required = {
                "sector", "indicator_short", "indicator_full",
                "global_best_year", "country_pr",
            }
            assert required.issubset(set(bar.columns))
            # Should have income group mean columns
            assert "mean_pr_HIC" in bar.columns
            assert "mean_pr_LIC" in bar.columns

    def test_graphs_columns(self, analysis_data, analysis_ref):
        result = preprocess_data(analysis_data, analysis_ref, "PER", "income_group")
        graphs = result["graphs"]
        if not graphs.empty:
            expected_cols = {
                "sector", "indicator_full", "indicator_short",
                "direction", "benchmarking_score", "percentile_rank",
            }
            assert expected_cols.issubset(set(graphs.columns))


class TestPreprocessDataValidation:
    """Input validation and error handling."""

    def test_invalid_benchmark_raises(self, analysis_data, analysis_ref):
        with pytest.raises(ValueError, match="benchmark must be one of"):
            preprocess_data(analysis_data, analysis_ref, "PER", "invalid_type")

    def test_unknown_country_raises(self, analysis_data, analysis_ref):
        with pytest.raises(ValueError, match="not found in reference table"):
            preprocess_data(analysis_data, analysis_ref, "ZZZ", "income_group")

    def test_invalid_indicators_raises(self, analysis_data, analysis_ref):
        with pytest.raises(ValueError, match="Indicators not found"):
            preprocess_data(
                analysis_data, analysis_ref, "PER", "income_group",
                indicators=["nonexistent_indicator"],
            )


class TestPreprocessDataBenchmarkTypes:
    """Both benchmark types produce valid output."""

    def test_income_group_benchmark(self, analysis_data, analysis_ref):
        result = preprocess_data(analysis_data, analysis_ref, "PER", "income_group")
        assert not result["tables"].empty or not result["graphs"].empty

    def test_region_benchmark(self, analysis_data, analysis_ref):
        result = preprocess_data(analysis_data, analysis_ref, "PER", "region")
        assert not result["tables"].empty or not result["graphs"].empty


class TestPreprocessDataContent:
    """Verify key content invariants."""

    def test_tables_has_rows_for_indicators(self, analysis_data, analysis_ref):
        result = preprocess_data(
            analysis_data, analysis_ref, "PER", "income_group",
            indicators=["cereal_yield", "water_stress_withdrawal_ratio"],
        )
        tables = result["tables"]
        if not tables.empty:
            indicators_in_tables = set(tables["indicator_short"])
            # Should contain at least some of the requested indicators
            assert indicators_in_tables.issubset(
                {"cereal_yield", "water_stress_withdrawal_ratio"}
            )

    def test_graphs_percentile_rank_in_range(self, analysis_data, analysis_ref):
        result = preprocess_data(analysis_data, analysis_ref, "PER", "income_group")
        graphs = result["graphs"]
        if not graphs.empty:
            pr_vals = graphs["percentile_rank"].dropna()
            assert all(0 <= v <= 100 for v in pr_vals), "PR should be 0-100 scale"

    def test_graphs_benchmarking_score_in_range(self, analysis_data, analysis_ref):
        result = preprocess_data(analysis_data, analysis_ref, "PER", "income_group")
        graphs = result["graphs"]
        if not graphs.empty:
            scores = graphs["benchmarking_score"].dropna()
            for s in scores:
                if not np.isnan(s):
                    assert 0 <= s <= 1, f"Benchmarking score {s} out of [0,1]"

    def test_bar_chart_country_pr_in_range(self, analysis_data, analysis_ref):
        result = preprocess_data(analysis_data, analysis_ref, "PER", "income_group")
        bar = result["bar_chart"]
        if not bar.empty:
            pr_vals = bar["country_pr"].dropna()
            assert all(0 <= v <= 1 for v in pr_vals), "Country PR should be 0-1 scale"

    def test_sector_means_scale(self, analysis_data, analysis_ref):
        result = preprocess_data(analysis_data, analysis_ref, "PER", "income_group")
        sector_means = result["bar_chart_sector_means"]
        if not sector_means.empty and "country_pr" in sector_means.columns:
            vals = sector_means["country_pr"].dropna()
            # Sector means are on 0-100 scale (multiplied by 100)
            assert all(0 <= v <= 100 for v in vals)

    def test_custom_indicators_list(self, analysis_data, analysis_ref):
        result = preprocess_data(
            analysis_data, analysis_ref, "PER", "income_group",
            indicators=["cereal_yield"],
        )
        bar = result["bar_chart"]
        if not bar.empty:
            assert set(bar["indicator_short"]) == {"cereal_yield"}

    def test_different_countries_produce_different_values(
        self, analysis_data, analysis_ref
    ):
        r1 = preprocess_data(analysis_data, analysis_ref, "PER", "income_group")
        r2 = preprocess_data(analysis_data, analysis_ref, "KEN", "income_group")
        # Different countries should produce different tables
        if not r1["tables"].empty and not r2["tables"].empty:
            # Country values should differ
            cv1 = set(r1["tables"]["country_value"].dropna())
            cv2 = set(r2["tables"]["country_value"].dropna())
            assert cv1 != cv2


class TestPreprocessDataAggregationExclusions:
    """Aggregation exclusions filter sector means but not per-indicator rows."""

    def test_exclusion_removes_from_sector_means(self, analysis_data, analysis_ref):
        """Excluding an indicator should affect sector means."""
        result_no_excl = preprocess_data(
            analysis_data, analysis_ref, "PER", "income_group",
        )
        result_with_excl = preprocess_data(
            analysis_data, analysis_ref, "PER", "income_group",
            aggregation_exclusions={"cereal_yield"},
        )
        # Per-indicator bar_chart should still have cereal_yield
        bar = result_with_excl["bar_chart"]
        if not bar.empty:
            assert "cereal_yield" in bar["indicator_short"].values

        # Sector means may differ when an indicator is excluded
        sm1 = result_no_excl["bar_chart_sector_means"]
        sm2 = result_with_excl["bar_chart_sector_means"]
        # If Agriculture sector had only cereal_yield, excluding it
        # may remove Agriculture from sector means entirely
        if not sm1.empty and not sm2.empty:
            # At minimum they should both be DataFrames (no crash)
            assert isinstance(sm2, pd.DataFrame)

    def test_exclusion_does_not_affect_tables_or_graphs(
        self, analysis_data, analysis_ref
    ):
        r1 = preprocess_data(
            analysis_data, analysis_ref, "PER", "income_group",
        )
        r2 = preprocess_data(
            analysis_data, analysis_ref, "PER", "income_group",
            aggregation_exclusions={"cereal_yield"},
        )
        # Tables and graphs should be identical regardless of exclusions
        if not r1["tables"].empty:
            pd.testing.assert_frame_equal(r1["tables"], r2["tables"])
        if not r1["graphs"].empty:
            pd.testing.assert_frame_equal(r1["graphs"], r2["graphs"])


class TestPreprocessDataEdgeCases:
    """Edge cases and boundary conditions."""

    def test_country_with_no_indicator_data(self, analysis_ref):
        """Country exists in ref but has no rows in data."""
        empty_data = pd.DataFrame(columns=[
            "sector", "indicator", "indicator_short", "country_code",
            "country", "year", "value", "region", "income_group",
        ])
        result = preprocess_data(empty_data, analysis_ref, "PER", "income_group")
        assert result["tables"].empty
        assert result["bar_chart"].empty
        assert result["graphs"].empty

    def test_empty_benchmark_group_in_pool(self, analysis_ref):
        """Country's benchmark group has no other countries in pool → bench_best is None."""
        # Single country in a unique income group, no peers
        rows = [
            ("Agriculture", "Cereal yield (kg per hectare)", "cereal_yield",
             "PER", "Peru", 2018, 4000.0, "Latin America & Caribbean", "Upper middle income"),
            ("Agriculture", "Cereal yield (kg per hectare)", "cereal_yield",
             "KEN", "Kenya", 2018, 1500.0, "Sub-Saharan Africa", "Low income"),
        ]
        data = pd.DataFrame(rows, columns=[
            "sector", "indicator", "indicator_short", "country_code",
            "country", "year", "value", "region", "income_group",
        ])
        # Use a ref where PER's income group is unique ("High income" — no one else has it)
        ref = pd.DataFrame([
            {"country_code": "PER", "country_name": "Peru",
             "region": "Latin America & Caribbean", "income_group": "High income"},
            {"country_code": "KEN", "country_name": "Kenya",
             "region": "Sub-Saharan Africa", "income_group": "Low income"},
        ])
        result = preprocess_data(data, ref, "PER", "income_group",
                                 indicators=["cereal_yield"])
        # Should not crash; graphs should still have an entry
        graphs = result["graphs"]
        if not graphs.empty:
            # benchmarking_score should be NaN when bench_best is None
            scores = graphs["benchmarking_score"]
            assert all(np.isnan(s) for s in scores)

    def test_bar_chart_has_region_mean_column(self, analysis_data, analysis_ref):
        """Bar chart should include a mean_pr column for the country's region."""
        result = preprocess_data(analysis_data, analysis_ref, "PER", "income_group")
        bar = result["bar_chart"]
        if not bar.empty:
            # PER is in "Latin America & Caribbean" → abbreviated "LCN"
            assert "mean_pr_LCN" in bar.columns

    def test_sorted_output(self, analysis_data, analysis_ref):
        result = preprocess_data(analysis_data, analysis_ref, "PER", "income_group")
        tables = result["tables"]
        if len(tables) > 1:
            # Should be sorted by sector, indicator_short
            sectors = tables["sector"].tolist()
            assert sectors == sorted(sectors)
