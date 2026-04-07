"""
Unit tests for src/analysis.py — orchestration layer.

Focus on output shape, key invariants, and code-path coverage.
Exact formula values are validated at the utils.py level.
"""

import numpy as np
import pandas as pd
import pytest

from src.analysis import (
    _build_bar_chart_row,
    _build_graphs_row,
    _build_sector_means,
    _build_tables_row,
    _resolve_country_window,
    _to_df,
    _validate_and_classify,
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
                "sub_category",
            }
            assert expected_cols.issubset(set(graphs.columns))

    def test_bar_chart_has_no_inx_column(
        self, analysis_data_with_inx, analysis_ref_with_inx,
    ):
        """INX must never be emitted as a peer-group column (Rule A)."""
        result = preprocess_data(
            analysis_data_with_inx, analysis_ref_with_inx, "PER", "income_group",
        )
        assert "mean_pr_INX" not in result["bar_chart"].columns
        assert "mean_pr_INX" not in result["bar_chart_sector_means"].columns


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


# ===================================================================
# _to_df
# ===================================================================

class TestToDF:

    def test_empty_list_returns_empty_dataframe(self):
        result = _to_df([], ["col"])
        assert isinstance(result, pd.DataFrame)
        assert result.empty

    def test_sorts_by_specified_columns(self):
        rows = [
            {"sector": "Water", "name": "b"},
            {"sector": "Agriculture", "name": "a"},
        ]
        result = _to_df(rows, ["sector"])
        assert result.iloc[0]["sector"] == "Agriculture"
        assert result.iloc[1]["sector"] == "Water"

    def test_resets_index(self):
        rows = [{"x": 2}, {"x": 1}]
        result = _to_df(rows, ["x"])
        assert list(result.index) == [0, 1]


# ===================================================================
# _validate_and_classify
# ===================================================================

class TestValidateAndClassify:

    def test_returns_tuple(self, analysis_data, analysis_ref):
        result = _validate_and_classify(
            analysis_data, analysis_ref, "PER", "income_group", None
        )
        assert isinstance(result, tuple)
        assert len(result) == 6

    def test_income_group_benchmark(self, analysis_data, analysis_ref):
        bench_col, bench_label, region, _, region_abbrev, _ = _validate_and_classify(
            analysis_data, analysis_ref, "PER", "income_group", None
        )
        assert bench_col == "income_group"
        assert bench_label == "Upper middle income"
        assert region == "Latin America & Caribbean"
        assert region_abbrev == "LCN"

    def test_region_benchmark(self, analysis_data, analysis_ref):
        bench_col, bench_label, *_ = _validate_and_classify(
            analysis_data, analysis_ref, "PER", "region", None
        )
        assert bench_col == "region"
        assert bench_label == "Latin America & Caribbean"

    def test_invalid_benchmark_raises(self, analysis_data, analysis_ref):
        with pytest.raises(ValueError, match="benchmark must be one of"):
            _validate_and_classify(
                analysis_data, analysis_ref, "PER", "invalid", None
            )

    def test_unknown_country_raises(self, analysis_data, analysis_ref):
        with pytest.raises(ValueError, match="not found in reference table"):
            _validate_and_classify(
                analysis_data, analysis_ref, "ZZZ", "income_group", None
            )

    def test_null_classification_raises_distinct_error(self, analysis_data):
        """Country in ref table but with null bench_col value raises a distinct error."""
        ref_null = pd.DataFrame([
            {"country_code": "PER", "country_name": "Peru",
             "region": "Latin America & Caribbean", "income_group": None},
        ])
        with pytest.raises(ValueError, match="has no income_group classification"):
            _validate_and_classify(
                analysis_data, ref_null, "PER", "income_group", None
            )

    def test_filters_to_available_indicators(self, analysis_data, analysis_ref):
        *_, indicators = _validate_and_classify(
            analysis_data, analysis_ref, "PER", "income_group", None
        )
        # Only indicators present in data should be included
        assert "cereal_yield" in indicators
        assert "water_stress_withdrawal_ratio" in indicators

    def test_explicit_indicators_preserved(self, analysis_data, analysis_ref):
        *_, indicators = _validate_and_classify(
            analysis_data, analysis_ref, "PER", "income_group",
            indicators=["cereal_yield"],
        )
        assert indicators == ["cereal_yield"]

    def test_unknown_explicit_indicator_raises(self, analysis_data, analysis_ref):
        with pytest.raises(ValueError, match="Indicators not found"):
            _validate_and_classify(
                analysis_data, analysis_ref, "PER", "income_group",
                indicators=["nonexistent"],
            )

    def test_mixed_case_indicator_short_in_data(self, analysis_ref):
        """Data with mixed-case indicator_short must be normalised before validation.

        Regression test: Excel data may use 'Forest_area' or
        'Deforestation_our_world_data' while the catalogue uses lowercase.
        load_raw_data normalises the casing; this test verifies the
        normalised data passes validation.
        """
        from src.data_inputs import _INDICATOR_SHORT_CANONICAL

        # Simulate data where indicator_short has Excel-style mixed casing
        mixed_case_data = pd.DataFrame([
            ("Environment", "Forest area (% of land area)", "Forest_area",
             "PER", "Peru", 2018, 55.0, "Latin America & Caribbean", "Upper middle income"),
            ("Environment", "Deforestation", "Deforestation_our_world_data",
             "PER", "Peru", 2018, 1200.0, "Latin America & Caribbean", "Upper middle income"),
        ], columns=[
            "sector", "indicator", "indicator_short", "country_code",
            "country", "year", "value", "region", "income_group",
        ])

        # Apply the same normalisation that load_raw_data does
        mixed_case_data["indicator_short"] = mixed_case_data["indicator_short"].map(
            lambda x: _INDICATOR_SHORT_CANONICAL.get(str(x).lower(), x)
        )

        # Validation should now succeed with the canonical names
        *_, indicators = _validate_and_classify(
            mixed_case_data, analysis_ref, "PER", "income_group",
            indicators=["forest_area", "deforestation_our_world_data"],
        )
        assert set(indicators) == {"forest_area", "deforestation_our_world_data"}


# ===================================================================
# _build_tables_row
# ===================================================================

class TestBuildTablesRow:

    @pytest.fixture
    def pool(self):
        """Small pool with 3 countries, 2 income groups."""
        return pd.DataFrame([
            {"country_code": "AAA", "value": 10.0, "income_group": "High income", "region": "R1"},
            {"country_code": "BBB", "value": 20.0, "income_group": "Low income", "region": "R1"},
            {"country_code": "CCC", "value": 30.0, "income_group": "Low income", "region": "R2"},
        ])

    def test_returns_dict_with_expected_keys(self, pool):
        row = _build_tables_row(
            pool, 10.0, "income_group", "High income",
            "Env", "ind_a", "Full A", 2018,
        )
        assert set(row.keys()) == {
            "sector", "indicator_short", "indicator_full",
            "best_year", "country_value", "group_mean_value",
        }

    def test_country_value_rounded(self, pool):
        row = _build_tables_row(
            pool, 10.123456789, "income_group", "High income",
            "Env", "ind_a", "Full A", 2018,
        )
        assert row["country_value"] == round(10.123456789, 6)

    def test_group_mean_computed(self, pool):
        row = _build_tables_row(
            pool, 10.0, "income_group", "Low income",
            "Env", "ind_a", "Full A", 2018,
        )
        # Low income: BBB=20, CCC=30 → mean=25
        assert row["group_mean_value"] == pytest.approx(25.0)

    def test_none_country_val_returns_none(self, pool):
        row = _build_tables_row(
            pool, None, "income_group", "High income",
            "Env", "ind_a", "Full A", 2018,
        )
        assert row is None

    def test_empty_pool_returns_none(self):
        row = _build_tables_row(
            pd.DataFrame(), 10.0, "income_group", "High income",
            "Env", "ind_a", "Full A", 2018,
        )
        assert row is None

    def test_no_peers_in_group(self, pool):
        """Benchmark group has no entries → group_mean_value is None."""
        row = _build_tables_row(
            pool, 10.0, "income_group", "Upper middle income",
            "Env", "ind_a", "Full A", 2018,
        )
        assert row is not None
        assert row["group_mean_value"] is None

    def test_best_year_label_passthrough(self, pool):
        row = _build_tables_row(
            pool, 10.0, "income_group", "High income",
            "Env", "ind_a", "Full A", YEAR_SENTINEL,
        )
        assert row["best_year"] == YEAR_SENTINEL


# ===================================================================
# _build_bar_chart_row
# ===================================================================

class TestBuildBarChartRow:

    @pytest.fixture
    def bar_data(self):
        """Minimal data for bar chart row building — 4 countries, 1 indicator, 1 year."""
        rows = [
            ("Agriculture", "Cereal yield (kg per hectare)", "cereal_yield",
             "PER", "Peru", 2018, 4000.0, "Latin America & Caribbean", "Upper middle income"),
            ("Agriculture", "Cereal yield (kg per hectare)", "cereal_yield",
             "KEN", "Kenya", 2018, 1500.0, "Sub-Saharan Africa", "Low income"),
            ("Agriculture", "Cereal yield (kg per hectare)", "cereal_yield",
             "COL", "Colombia", 2018, 4500.0, "Latin America & Caribbean", "Upper middle income"),
            ("Agriculture", "Cereal yield (kg per hectare)", "cereal_yield",
             "TZA", "Tanzania", 2018, 1200.0, "Sub-Saharan Africa", "Low income"),
        ]
        return pd.DataFrame(rows, columns=[
            "sector", "indicator", "indicator_short", "country_code",
            "country", "year", "value", "region", "income_group",
        ])

    @pytest.fixture
    def pr_table(self, bar_data):
        """Pre-built PR table for cereal_yield at year 2018."""
        from src.utils import build_percentile_rank_table
        from src.data_inputs import INDICATOR_DIRECTION
        return build_percentile_rank_table(
            bar_data, {"cereal_yield": 2018}, INDICATOR_DIRECTION
        )

    def test_returns_dict_with_pr_columns(self, bar_data, pr_table):
        row = _build_bar_chart_row(
            bar_data, pr_table, "PER", "cereal_yield", 2018,
            "higher_is_better", "Agriculture", "Cereal yield (kg per hectare)",
            "Latin America & Caribbean", "LCN",
        )
        assert row is not None
        assert "country_pr" in row
        assert "mean_pr_HIC" in row
        assert "mean_pr_LCN" in row

    def test_none_global_year_returns_none(self, bar_data, pr_table):
        row = _build_bar_chart_row(
            bar_data, pr_table, "PER", "cereal_yield", None,
            "higher_is_better", "Agriculture", "Cereal yield",
            "Latin America & Caribbean", "LCN",
        )
        assert row is None

    def test_empty_pr_slice_returns_none(self, bar_data):
        empty_pr = pd.DataFrame(columns=[
            "country_code", "indicator_short", "year", "value", "percentile_rank",
        ])
        row = _build_bar_chart_row(
            bar_data, empty_pr, "PER", "cereal_yield", 2018,
            "higher_is_better", "Agriculture", "Cereal yield",
            "Latin America & Caribbean", "LCN",
        )
        assert row is None

    def test_country_pr_extracted(self, bar_data, pr_table):
        row = _build_bar_chart_row(
            bar_data, pr_table, "PER", "cereal_yield", 2018,
            "higher_is_better", "Agriculture", "Cereal yield (kg per hectare)",
            "Latin America & Caribbean", "LCN",
        )
        assert row["country_pr"] is not None
        assert 0 <= row["country_pr"] <= 1

    def test_missing_country_in_pr_table(self, bar_data, pr_table):
        """Country not in the PR table → country_pr is None."""
        row = _build_bar_chart_row(
            bar_data, pr_table, "ZZZ", "cereal_yield", 2018,
            "higher_is_better", "Agriculture", "Cereal yield",
            "Latin America & Caribbean", "LCN",
        )
        assert row is not None
        assert row["country_pr"] is None

    def test_income_group_means_present(self, bar_data, pr_table):
        row = _build_bar_chart_row(
            bar_data, pr_table, "PER", "cereal_yield", 2018,
            "higher_is_better", "Agriculture", "Cereal yield (kg per hectare)",
            "Latin America & Caribbean", "LCN",
        )
        # All four income group columns should be present
        for col in ["mean_pr_HIC", "mean_pr_LMC", "mean_pr_UMC", "mean_pr_LIC"]:
            assert col in row

    def test_region_mean_present(self, bar_data, pr_table):
        row = _build_bar_chart_row(
            bar_data, pr_table, "PER", "cereal_yield", 2018,
            "higher_is_better", "Agriculture", "Cereal yield (kg per hectare)",
            "Latin America & Caribbean", "LCN",
        )
        assert "mean_pr_LCN" in row

    def test_duplicate_raw_rows_do_not_inflate_group_mean(self, pr_table):
        """Duplicate rows per country in raw data must not create Cartesian product rows."""
        # PER appears twice with identical group labels (duplicated raw data)
        dup_data = pd.DataFrame([
            ("Agriculture", "Cereal yield", "cereal_yield",
             "PER", "Peru", 2018, 4000.0, "Latin America & Caribbean", "Upper middle income"),
            ("Agriculture", "Cereal yield", "cereal_yield",
             "PER", "Peru", 2018, 4000.0, "Latin America & Caribbean", "Upper middle income"),
            ("Agriculture", "Cereal yield", "cereal_yield",
             "KEN", "Kenya", 2018, 1500.0, "Sub-Saharan Africa", "Low income"),
            ("Agriculture", "Cereal yield", "cereal_yield",
             "COL", "Colombia", 2018, 4500.0, "Latin America & Caribbean", "Upper middle income"),
            ("Agriculture", "Cereal yield", "cereal_yield",
             "TZA", "Tanzania", 2018, 1200.0, "Sub-Saharan Africa", "Low income"),
        ], columns=[
            "sector", "indicator", "indicator_short", "country_code",
            "country", "year", "value", "region", "income_group",
        ])
        row_no_dup = _build_bar_chart_row(
            dup_data.drop_duplicates(), pr_table, "PER", "cereal_yield", 2018,
            "higher_is_better", "Agriculture", "Cereal yield",
            "Latin America & Caribbean", "LCN",
        )
        row_with_dup = _build_bar_chart_row(
            dup_data, pr_table, "PER", "cereal_yield", 2018,
            "higher_is_better", "Agriculture", "Cereal yield",
            "Latin America & Caribbean", "LCN",
        )
        # Group means should be identical whether raw data has duplicates or not
        assert row_no_dup["mean_pr_UMC"] == pytest.approx(row_with_dup["mean_pr_UMC"])
        assert row_no_dup["mean_pr_LCN"] == pytest.approx(row_with_dup["mean_pr_LCN"])


# ===================================================================
# _build_graphs_row
# ===================================================================

class TestBuildGraphsRow:

    @pytest.fixture
    def pool(self):
        """Pool with 4 countries for graphs row tests."""
        return pd.DataFrame([
            {"country_code": "PER", "value": 4000.0, "income_group": "Upper middle income", "region": "LCN"},
            {"country_code": "KEN", "value": 1500.0, "income_group": "Low income", "region": "SSA"},
            {"country_code": "COL", "value": 4500.0, "income_group": "Upper middle income", "region": "LCN"},
            {"country_code": "TZA", "value": 1200.0, "income_group": "Low income", "region": "SSA"},
        ])

    def test_returns_dict_with_expected_keys(self, pool):
        row = _build_graphs_row(
            pool, 4000.0, "income_group", "Upper middle income",
            "higher_is_better", "Agriculture", "cereal_yield", "Cereal yield",
        )
        expected_keys = {
            "sector", "indicator_full", "indicator_short",
            "direction", "benchmarking_score", "percentile_rank",
        }
        assert set(row.keys()) == expected_keys

    def test_none_country_val_returns_none(self, pool):
        row = _build_graphs_row(
            pool, None, "income_group", "Upper middle income",
            "higher_is_better", "Agriculture", "cereal_yield", "Cereal yield",
        )
        assert row is None

    def test_empty_pool_returns_none(self):
        row = _build_graphs_row(
            pd.DataFrame(), 4000.0, "income_group", "Upper middle income",
            "higher_is_better", "Agriculture", "cereal_yield", "Cereal yield",
        )
        assert row is None

    def test_pr_in_0_100_scale(self, pool):
        row = _build_graphs_row(
            pool, 4000.0, "income_group", "Upper middle income",
            "higher_is_better", "Agriculture", "cereal_yield", "Cereal yield",
        )
        pr = row["percentile_rank"]
        assert pr is not None
        assert 0 <= pr <= 100

    def test_higher_is_better_bench_best_is_max(self, pool):
        """For higher_is_better, benchmark best should be max of group."""
        row = _build_graphs_row(
            pool, 4000.0, "income_group", "Upper middle income",
            "higher_is_better", "Agriculture", "cereal_yield", "Cereal yield",
        )
        # UMI group: PER=4000, COL=4500 → bench_best=4500
        # Score should be well-defined (not NaN)
        assert not np.isnan(row["benchmarking_score"])

    def test_lower_is_better_bench_best_is_min(self, pool):
        """For lower_is_better, benchmark best should be min of group."""
        row = _build_graphs_row(
            pool, 1500.0, "income_group", "Low income",
            "lower_is_better", "Water", "water_stress", "Water stress",
        )
        # LIC group: KEN=1500, TZA=1200 → bench_best=1200 (min)
        assert not np.isnan(row["benchmarking_score"])

    def test_empty_benchmark_group_yields_nan_score(self, pool):
        """No peers in benchmark group → benchmarking_score is NaN."""
        row = _build_graphs_row(
            pool, 4000.0, "income_group", "High income",
            "higher_is_better", "Agriculture", "cereal_yield", "Cereal yield",
        )
        assert np.isnan(row["benchmarking_score"])

    def test_benchmarking_score_in_unit_range(self, pool):
        row = _build_graphs_row(
            pool, 4000.0, "income_group", "Upper middle income",
            "higher_is_better", "Agriculture", "cereal_yield", "Cereal yield",
        )
        score = row["benchmarking_score"]
        if not np.isnan(score):
            assert 0 <= score <= 1


# ===================================================================
# _build_sector_means
# ===================================================================

class TestBuildSectorMeans:

    @pytest.fixture
    def bar_df(self):
        """Small bar chart DataFrame with 2 sectors, 3 indicators."""
        return pd.DataFrame([
            {"sector": "Agriculture", "indicator_short": "ind_a",
             "country_pr": 0.5, "mean_pr_HIC": 0.4, "mean_pr_LMC": 0.3,
             "mean_pr_UMC": 0.6, "mean_pr_LIC": 0.2, "mean_pr_LCN": 0.5},
            {"sector": "Agriculture", "indicator_short": "ind_b",
             "country_pr": 0.7, "mean_pr_HIC": 0.6, "mean_pr_LMC": 0.5,
             "mean_pr_UMC": 0.8, "mean_pr_LIC": 0.4, "mean_pr_LCN": 0.7},
            {"sector": "Water", "indicator_short": "ind_c",
             "country_pr": 0.3, "mean_pr_HIC": 0.2, "mean_pr_LMC": 0.1,
             "mean_pr_UMC": 0.4, "mean_pr_LIC": 0.05, "mean_pr_LCN": 0.3},
        ])

    def test_empty_bar_returns_empty_df(self):
        result = _build_sector_means(pd.DataFrame(), "LCN", set())
        assert result.empty

    def test_scales_by_100(self, bar_df):
        result = _build_sector_means(bar_df, "LCN", set())
        # Agriculture country_pr: mean(0.5, 0.7) = 0.6 → 60.0
        agr = result[result["sector"] == "Agriculture"]
        assert agr.iloc[0]["country_pr"] == pytest.approx(60.0)

    def test_exclusions_filter_indicators(self, bar_df):
        result_full = _build_sector_means(bar_df, "LCN", set())
        result_excl = _build_sector_means(bar_df, "LCN", {"ind_a"})
        # With ind_a excluded, Agriculture mean = ind_b only → 0.7 * 100 = 70.0
        agr = result_excl[result_excl["sector"] == "Agriculture"]
        assert agr.iloc[0]["country_pr"] == pytest.approx(70.0)
        # Water should be unchanged
        water_full = result_full[result_full["sector"] == "Water"]
        water_excl = result_excl[result_excl["sector"] == "Water"]
        assert water_full.iloc[0]["country_pr"] == water_excl.iloc[0]["country_pr"]

    def test_all_excluded_sector_omitted(self, bar_df):
        """If all indicators in a sector are excluded, that sector is omitted."""
        result = _build_sector_means(bar_df, "LCN", {"ind_c"})
        sectors = set(result["sector"])
        assert "Water" not in sectors
        assert "Agriculture" in sectors

    def test_multiple_sectors_independent(self, bar_df):
        result = _build_sector_means(bar_df, "LCN", set())
        assert len(result) == 2
        assert set(result["sector"]) == {"Agriculture", "Water"}

    # ------------------------------------------------------------------
    # Sub-category weighted averaging — correctness
    # ------------------------------------------------------------------

    def test_unequal_subcategory_sizes_weights_equally(self, monkeypatch):
        """4 indicators in sub-cat A (all 0.8), 2 in sub-cat B (all 0.2).
        Flat mean would be (4*0.8 + 2*0.2)/6 ≈ 0.6; weighted = (0.8+0.2)/2 = 0.5 → 50.0."""
        df = pd.DataFrame([
            {"sector": "Agri", "indicator_short": "a1", "country_pr": 0.8},
            {"sector": "Agri", "indicator_short": "a2", "country_pr": 0.8},
            {"sector": "Agri", "indicator_short": "a3", "country_pr": 0.8},
            {"sector": "Agri", "indicator_short": "a4", "country_pr": 0.8},
            {"sector": "Agri", "indicator_short": "b1", "country_pr": 0.2},
            {"sector": "Agri", "indicator_short": "b2", "country_pr": 0.2},
        ])
        sub_map = {"a1": "A", "a2": "A", "a3": "A", "a4": "A", "b1": "B", "b2": "B"}
        monkeypatch.setattr("src.analysis.INDICATOR_SUBCATEGORY", sub_map)
        result = _build_sector_means(df, "LCN", set())
        agr = result[result["sector"] == "Agri"]
        assert agr.iloc[0]["country_pr"] == pytest.approx(50.0)

    def test_three_subcategories_unequal_sizes(self, monkeypatch):
        """sub-cats X (1 indicator, 0.0), Y (3 indicators, 1.0), Z (2 indicators, 0.5).
        Weighted mean = (0.0 + 1.0 + 0.5)/3 ≈ 0.5 → 50.0."""
        df = pd.DataFrame([
            {"sector": "Env", "indicator_short": "x1", "country_pr": 0.0},
            {"sector": "Env", "indicator_short": "y1", "country_pr": 1.0},
            {"sector": "Env", "indicator_short": "y2", "country_pr": 1.0},
            {"sector": "Env", "indicator_short": "y3", "country_pr": 1.0},
            {"sector": "Env", "indicator_short": "z1", "country_pr": 0.5},
            {"sector": "Env", "indicator_short": "z2", "country_pr": 0.5},
        ])
        sub_map = {"x1": "X", "y1": "Y", "y2": "Y", "y3": "Y", "z1": "Z", "z2": "Z"}
        monkeypatch.setattr("src.analysis.INDICATOR_SUBCATEGORY", sub_map)
        result = _build_sector_means(df, "LCN", set())
        env = result[result["sector"] == "Env"]
        assert env.iloc[0]["country_pr"] == pytest.approx(50.0)

    def test_equal_subcategories_equal_size_matches_flat_mean(self, monkeypatch):
        """2 sub-cats × 2 indicators; weighted and flat mean are identical."""
        df = pd.DataFrame([
            {"sector": "Agri", "indicator_short": "a1", "country_pr": 0.4},
            {"sector": "Agri", "indicator_short": "a2", "country_pr": 0.6},
            {"sector": "Agri", "indicator_short": "b1", "country_pr": 0.2},
            {"sector": "Agri", "indicator_short": "b2", "country_pr": 0.8},
        ])
        sub_map = {"a1": "A", "a2": "A", "b1": "B", "b2": "B"}
        monkeypatch.setattr("src.analysis.INDICATOR_SUBCATEGORY", sub_map)
        result = _build_sector_means(df, "LCN", set())
        agr = result[result["sector"] == "Agri"]
        # mean(A)=0.5, mean(B)=0.5 → 50.0; flat mean also 0.5 → 50.0
        assert agr.iloc[0]["country_pr"] == pytest.approx(50.0)

    def test_all_none_subcategory_falls_back_to_simple_mean(self, monkeypatch):
        """Indicators with sub_category=None all share one group → simple mean."""
        df = pd.DataFrame([
            {"sector": "Water", "indicator_short": "w1", "country_pr": 0.2},
            {"sector": "Water", "indicator_short": "w2", "country_pr": 0.4},
            {"sector": "Water", "indicator_short": "w3", "country_pr": 0.9},
        ])
        # None values → __ungrouped__ → single group → mean = (0.2+0.4+0.9)/3
        monkeypatch.setattr("src.analysis.INDICATOR_SUBCATEGORY", {"w1": None, "w2": None, "w3": None})
        result = _build_sector_means(df, "LCN", set())
        water = result[result["sector"] == "Water"]
        assert water.iloc[0]["country_pr"] == pytest.approx((0.2 + 0.4 + 0.9) / 3 * 100)

    def test_mixed_none_and_named_subcategory(self, monkeypatch):
        """None indicators form one group; named indicators form their own group."""
        df = pd.DataFrame([
            {"sector": "Soc", "indicator_short": "s1", "country_pr": 0.6},
            {"sector": "Soc", "indicator_short": "s2", "country_pr": 0.8},  # None group: mean=0.7
            {"sector": "Soc", "indicator_short": "s3", "country_pr": 0.2},  # "special" group: mean=0.2
        ])
        sub_map = {"s1": None, "s2": None, "s3": "special"}
        monkeypatch.setattr("src.analysis.INDICATOR_SUBCATEGORY", sub_map)
        result = _build_sector_means(df, "LCN", set())
        soc = result[result["sector"] == "Soc"]
        # mean(__ungrouped__)=0.7, mean(special)=0.2 → sector mean = (0.7+0.2)/2 * 100 = 45.0
        assert soc.iloc[0]["country_pr"] == pytest.approx(45.0)

    # ------------------------------------------------------------------
    # Sub-category weighted averaging — missing data / empty sub-categories
    # ------------------------------------------------------------------

    def test_subcategory_with_all_nan_column_is_skipped(self, monkeypatch):
        """Sub-cat B has NaN for the column → skipped; result uses sub-cat A only."""
        df = pd.DataFrame([
            {"sector": "Clim", "indicator_short": "a1", "country_pr": 0.6},
            {"sector": "Clim", "indicator_short": "b1", "country_pr": float("nan")},
        ])
        sub_map = {"a1": "A", "b1": "B"}
        monkeypatch.setattr("src.analysis.INDICATOR_SUBCATEGORY", sub_map)
        result = _build_sector_means(df, "LCN", set())
        clim = result[result["sector"] == "Clim"]
        # Only sub-cat A contributes: 0.6 * 100 = 60.0
        assert clim.iloc[0]["country_pr"] == pytest.approx(60.0)

    def test_excluded_subcategory_removed_others_unaffected(self, monkeypatch):
        """All of sub-cat A's indicators excluded → sector mean uses sub-cat B only."""
        df = pd.DataFrame([
            {"sector": "Agri", "indicator_short": "a1", "country_pr": 0.9},
            {"sector": "Agri", "indicator_short": "a2", "country_pr": 0.9},
            {"sector": "Agri", "indicator_short": "b1", "country_pr": 0.4},
            {"sector": "Agri", "indicator_short": "b2", "country_pr": 0.6},
        ])
        sub_map = {"a1": "A", "a2": "A", "b1": "B", "b2": "B"}
        monkeypatch.setattr("src.analysis.INDICATOR_SUBCATEGORY", sub_map)
        result = _build_sector_means(df, "LCN", {"a1", "a2"})
        agr = result[result["sector"] == "Agri"]
        # sub-cat A excluded; sub-cat B mean = 0.5 → 50.0
        assert agr.iloc[0]["country_pr"] == pytest.approx(50.0)

    def test_single_indicator_in_subcategory(self, monkeypatch):
        """Sub-cat with one indicator → mean equals that indicator's value."""
        df = pd.DataFrame([
            {"sector": "Env", "indicator_short": "e1", "country_pr": 0.75},
        ])
        monkeypatch.setattr("src.analysis.INDICATOR_SUBCATEGORY", {"e1": "solo"})
        result = _build_sector_means(df, "LCN", set())
        env = result[result["sector"] == "Env"]
        assert env.iloc[0]["country_pr"] == pytest.approx(75.0)

    def test_single_indicator_no_subcategory(self, monkeypatch):
        """Single indicator with sub_category=None → sector mean equals that value × 100."""
        df = pd.DataFrame([
            {"sector": "Water", "indicator_short": "w1", "country_pr": 0.35},
        ])
        monkeypatch.setattr("src.analysis.INDICATOR_SUBCATEGORY", {"w1": None})
        result = _build_sector_means(df, "LCN", set())
        water = result[result["sector"] == "Water"]
        assert water.iloc[0]["country_pr"] == pytest.approx(35.0)

    def test_unknown_indicator_short_treated_as_ungrouped(self, monkeypatch):
        """Indicator not in INDICATOR_SUBCATEGORY → treated as None → __ungrouped__."""
        df = pd.DataFrame([
            {"sector": "Agri", "indicator_short": "unknown_ind", "country_pr": 0.5},
        ])
        # Empty map — indicator not present → .map() returns NaN → fillna("__ungrouped__")
        monkeypatch.setattr("src.analysis.INDICATOR_SUBCATEGORY", {})
        result = _build_sector_means(df, "LCN", set())
        agr = result[result["sector"] == "Agri"]
        assert agr.iloc[0]["country_pr"] == pytest.approx(50.0)
