"""
Tests for src/utils2.py — v2 orchestration helpers.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from src.utils import YEAR_SENTINEL
from src.utils2 import (
    build_global_percentile_rank_table,
    classify_relative_performance,
    compute_all_group_mean_percentiles,
    compute_benchmark_score,
    resolve_country_window,
)


# ═══════════════════════════════════════════════════════════════════════════
# Function 1: resolve_country_window
# ═══════════════════════════════════════════════════════════════════════════

class TestResolveCountryWindow:
    def test_year_none_returns_none_and_empty(self, sample_data):
        val, pool = resolve_country_window(sample_data, "AAA", "cereal_yield", None)
        assert val is None
        assert pool.empty

    def test_single_year_returns_value_and_pool(self, sample_data):
        val, pool = resolve_country_window(sample_data, "AAA", "cereal_yield", 2018)
        assert val == pytest.approx(10.0)
        assert len(pool) == 3  # AAA, BBB, CCC all have cereal_yield in 2018

    def test_missing_country_returns_none_value(self, sample_data):
        val, pool = resolve_country_window(sample_data, "ZZZ", "cereal_yield", 2018)
        assert val is None
        assert len(pool) == 3  # pool still has the 3 countries with data

    def test_post2010_averaging(self, sample_data):
        # AAA has cereal_yield in 2018 (10.0) and 2015 (8.0), both > 2010
        val, pool = resolve_country_window(
            sample_data, "AAA", "cereal_yield", YEAR_SENTINEL
        )
        assert val == pytest.approx(9.0)  # mean(10, 8)

    def test_pool_has_group_labels(self, sample_data):
        _, pool = resolve_country_window(sample_data, "AAA", "cereal_yield", 2018)
        assert "region" in pool.columns
        assert "income_group" in pool.columns


# ═══════════════════════════════════════════════════════════════════════════
# Function 2: build_global_percentile_rank_table
# ═══════════════════════════════════════════════════════════════════════════

class TestBuildGlobalPercentileRankTable:
    def test_output_columns(self, sample_data, indicator_metadata):
        best_years = {"cereal_yield": 2018}
        result = build_global_percentile_rank_table(
            sample_data, best_years, indicator_metadata
        )
        assert set(result.columns) == {
            "country_code", "indicator_short", "year", "value", "percentile_rank"
        }

    def test_none_year_skipped(self, sample_data, indicator_metadata):
        best_years = {"cereal_yield": None}
        result = build_global_percentile_rank_table(
            sample_data, best_years, indicator_metadata
        )
        assert result.empty

    def test_ranks_match_utils(self, sample_data, indicator_metadata):
        # cereal_yield 2018: values [10, 20, 30], higher_is_better
        # PRs: 10→0/2=0.0, 20→1/2=0.5, 30→1.0
        best_years = {"cereal_yield": 2018}
        result = build_global_percentile_rank_table(
            sample_data, best_years, indicator_metadata
        )
        aaa = result[result["country_code"] == "AAA"]["percentile_rank"].iloc[0]
        bbb = result[result["country_code"] == "BBB"]["percentile_rank"].iloc[0]
        ccc = result[result["country_code"] == "CCC"]["percentile_rank"].iloc[0]
        assert aaa == pytest.approx(0.0)
        assert bbb == pytest.approx(0.5)
        assert ccc == pytest.approx(1.0)

    def test_multiple_indicators(self, sample_data, indicator_metadata):
        best_years = {"cereal_yield": 2018, "water_stress_withdrawal_ratio": 2019}
        result = build_global_percentile_rank_table(
            sample_data, best_years, indicator_metadata
        )
        indicators = result["indicator_short"].unique()
        assert set(indicators) == {"cereal_yield", "water_stress_withdrawal_ratio"}


# ═══════════════════════════════════════════════════════════════════════════
# Function 3: compute_all_group_mean_percentiles
# ═══════════════════════════════════════════════════════════════════════════

class TestComputeAllGroupMeanPercentiles:
    def _make_inputs(self):
        """Helper: 4 countries with values [10, 20, 30, 40]."""
        all_values = pd.Series([10.0, 20.0, 30.0, 40.0], index=["A", "B", "C", "D"])
        group_labels_df = pd.DataFrame(
            {
                "income_group": ["High income", "High income", "Low income", "Low income"],
                "region": ["Region1", "Region1", "Region2", "Region2"],
            },
            index=["A", "B", "C", "D"],
        )
        return all_values, group_labels_df

    def test_returns_dict_with_expected_keys(self):
        all_values, group_labels_df = self._make_inputs()
        result = compute_all_group_mean_percentiles(
            all_values, group_labels_df, "higher_is_better", "Region1", "R1"
        )
        expected_keys = {"mean_pr_HIC", "mean_pr_LIC", "mean_pr_LMC", "mean_pr_UMC", "mean_pr_R1"}
        assert set(result.keys()) == expected_keys
        assert "mean_pr_INX" not in result

    def test_missing_group_returns_none(self):
        all_values, group_labels_df = self._make_inputs()
        result = compute_all_group_mean_percentiles(
            all_values, group_labels_df, "higher_is_better", "Region1", "R1"
        )
        # No UMC or LMC countries in fixture
        assert result["mean_pr_UMC"] is None
        assert result["mean_pr_LMC"] is None

    def test_inx_excluded_even_when_present_in_data(self):
        """INX countries in the pool must not produce a mean_pr_INX key."""
        all_values = pd.Series(
            [10.0, 20.0, 30.0, 40.0, 50.0], index=["A", "B", "C", "D", "E"]
        )
        group_labels_df = pd.DataFrame(
            {
                "income_group": [
                    "High income", "High income", "Low income",
                    "Not classified", "Not classified",
                ],
                "region": ["Region1"] * 5,
            },
            index=["A", "B", "C", "D", "E"],
        )
        result = compute_all_group_mean_percentiles(
            all_values, group_labels_df, "higher_is_better", "Region1", "R1"
        )
        assert "mean_pr_INX" not in result
        # Other groups still compute normally
        assert result["mean_pr_HIC"] is not None
        assert result["mean_pr_LIC"] is not None

    def test_higher_is_better_ranking(self):
        # values [10, 20, 30, 40], HIC = [A=10, B=20] → mean=15
        # PR of 15 in [10,20,30,40]: count(< 15) = 1 → 1/3 ≈ 0.333
        all_values, group_labels_df = self._make_inputs()
        result = compute_all_group_mean_percentiles(
            all_values, group_labels_df, "higher_is_better", "Region1", "R1"
        )
        assert result["mean_pr_HIC"] == pytest.approx(1.0 / 3.0, abs=1e-9)

    def test_lower_is_better_inverts(self):
        # Same mean=15, lower_is_better → 1 - 1/3 = 2/3
        all_values, group_labels_df = self._make_inputs()
        result = compute_all_group_mean_percentiles(
            all_values, group_labels_df, "lower_is_better", "Region1", "R1"
        )
        assert result["mean_pr_HIC"] == pytest.approx(2.0 / 3.0, abs=1e-9)


# ═══════════════════════════════════════════════════════════════════════════
# Function 4: classify_relative_performance
# ═══════════════════════════════════════════════════════════════════════════

class TestClassifyRelativePerformance:
    def test_beat_both(self):
        assert classify_relative_performance(80.0, 60.0, 50.0) == "beat_both"

    def test_beat_region_only(self):
        assert classify_relative_performance(55.0, 50.0, 70.0) == "beat_region"

    def test_beat_income_group_only(self):
        assert classify_relative_performance(55.0, 70.0, 50.0) == "beat_income_group"

    def test_beat_none(self):
        assert classify_relative_performance(30.0, 60.0, 50.0) == "beat_none"

    def test_equal_to_both_is_beat_none(self):
        assert classify_relative_performance(50.0, 50.0, 50.0) == "beat_none"

    def test_equal_to_region_beats_income_group(self):
        assert classify_relative_performance(50.0, 50.0, 40.0) == "beat_income_group"

    def test_country_pr_none_returns_none(self):
        assert classify_relative_performance(None, 60.0, 50.0) is None

    def test_both_comparisons_none_returns_none(self):
        assert classify_relative_performance(80.0, None, None) is None

    def test_region_none_beats_income_group(self):
        # region unavailable, country beats income group
        assert classify_relative_performance(80.0, None, 50.0) == "beat_income_group"

    def test_region_none_does_not_beat_income_group(self):
        assert classify_relative_performance(30.0, None, 50.0) == "beat_none"

    def test_income_group_none_beats_region(self):
        # income group unavailable, country beats region
        assert classify_relative_performance(80.0, 50.0, None) == "beat_region"

    def test_income_group_none_does_not_beat_region(self):
        assert classify_relative_performance(30.0, 50.0, None) == "beat_none"


# ═══════════════════════════════════════════════════════════════════════════
# Function 5: compute_benchmark_score
# ═══════════════════════════════════════════════════════════════════════════

class TestComputeBenchmarkScore:
    def test_basic_higher_is_better(self):
        # Pool [10, 50, 100], groups ["A","B","B"], country=50, bench_col="group", bench_label="B"
        # higher_is_better: bench_best = max(B) = max(50,100) = 100
        # world_worst = min(all) = 10
        # wwc = min(10, min(100, 50)) = 10
        # score = (10 - 50) / (10 - 100) = -40 / -90 = 4/9
        pool_df = pd.DataFrame({
            "country_code": ["X", "Y", "Z"],
            "value": [10.0, 50.0, 100.0],
            "group": ["A", "B", "B"],
        })
        score = compute_benchmark_score(
            pool_df, 50.0, "group", "B", "higher_is_better"
        )
        assert score == pytest.approx(4.0 / 9.0, abs=1e-6)

    def test_basic_lower_is_better(self):
        # Pool [10, 50, 100], groups ["A","B","B"], country=50, lower_is_better
        # bench_best = min(B) = 50
        # world_worst = max(all) = 100
        # wwc = max(100, max(50, 50)) = 100
        # score = (100 - 50) / (100 - 50) = 1.0
        pool_df = pd.DataFrame({
            "country_code": ["X", "Y", "Z"],
            "value": [10.0, 50.0, 100.0],
            "group": ["A", "B", "B"],
        })
        score = compute_benchmark_score(
            pool_df, 50.0, "group", "B", "lower_is_better"
        )
        assert score == pytest.approx(1.0, abs=1e-6)

    def test_none_country_val_returns_nan(self):
        pool_df = pd.DataFrame({
            "country_code": ["X"], "value": [10.0], "group": ["A"],
        })
        score = compute_benchmark_score(pool_df, None, "group", "A", "higher_is_better")
        assert np.isnan(score)

    def test_empty_group_returns_nan(self):
        pool_df = pd.DataFrame({
            "country_code": ["X"], "value": [10.0], "group": ["A"],
        })
        # bench_label "B" doesn't exist in pool
        score = compute_benchmark_score(pool_df, 10.0, "group", "B", "higher_is_better")
        assert np.isnan(score)

    def test_empty_pool_returns_nan(self):
        pool_df = pd.DataFrame(columns=["country_code", "value", "group"])
        score = compute_benchmark_score(pool_df, 10.0, "group", "A", "higher_is_better")
        assert np.isnan(score)
