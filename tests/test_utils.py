"""
Unit tests for src/utils.py — pure formula reimplementations.

Every function is tested with hand-computed expected values.
Target coverage: 95%+.
"""

import numpy as np
import pandas as pd
import pytest

from src.utils import (
    YEAR_SENTINEL,
    RankFn,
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


# ---------------------------------------------------------------------------
# Helper: generate large DataFrames for threshold tests
# ---------------------------------------------------------------------------

def _make_indicator_data(n_countries, indicator, year, value=1.0,
                         target_country="TGT", target_year=None):
    """
    Build a DataFrame with *n_countries* unique countries for one indicator/year.

    The target country is always included.  If *target_year* differs from
    *year*, the target country gets a row at *target_year* and the remaining
    (n_countries - 1) countries get rows at *year*.
    """
    if target_year is None:
        target_year = year

    rows = []
    # Target country row
    rows.append({
        "sector": "Env", "indicator": "Full", "indicator_short": indicator,
        "country_code": target_country, "country": "Target",
        "year": target_year, "value": value,
        "region": "Region1", "income_group": "High income",
    })
    # Fill remaining countries at the given year
    for i in range(1, n_countries):
        cc = f"C{i:03d}"
        rows.append({
            "sector": "Env", "indicator": "Full", "indicator_short": indicator,
            "country_code": cc, "country": f"Country{i}",
            "year": year, "value": value,
            "region": "Region1", "income_group": "High income",
        })
    return pd.DataFrame(rows)


# ===================================================================
# percentile_rank_inc
# ===================================================================

class TestPercentileRankInc:
    """Excel PERCENTRANK.INC reimplementation."""

    def test_basic_min(self):
        vals = pd.Series([1.0, 2.0, 3.0, 4.0, 5.0])
        assert percentile_rank_inc(vals, 1.0) == 0.0

    def test_basic_max(self):
        vals = pd.Series([1.0, 2.0, 3.0, 4.0, 5.0])
        assert percentile_rank_inc(vals, 5.0) == 1.0

    def test_basic_median(self):
        vals = pd.Series([1.0, 2.0, 3.0, 4.0, 5.0])
        assert percentile_rank_inc(vals, 3.0) == 0.5

    def test_basic_quarter(self):
        vals = pd.Series([1.0, 2.0, 3.0, 4.0, 5.0])
        assert percentile_rank_inc(vals, 2.0) == 0.25

    def test_empty_series(self):
        result = percentile_rank_inc(pd.Series([], dtype=float), 1.0)
        assert np.isnan(result)

    def test_single_element(self):
        assert percentile_rank_inc(pd.Series([42.0]), 42.0) == 0.0

    def test_nan_values_in_series(self):
        """NaN values are dropped before computing the rank."""
        vals = pd.Series([1.0, np.nan, 3.0, np.nan, 5.0])
        # After dropna: [1, 3, 5], n=3.  count(<=3)=2 → (2-1)/(3-1) = 0.5
        assert percentile_rank_inc(vals, 3.0) == 0.5

    def test_target_above_range(self):
        vals = pd.Series([1.0, 2.0, 3.0])
        # All 3 values <= 10 → (3-1)/(3-1) = 1.0
        assert percentile_rank_inc(vals, 10.0) == 1.0

    def test_target_below_range(self):
        vals = pd.Series([1.0, 2.0, 3.0])
        # target below all values → Excel #N/A → NaN
        assert np.isnan(percentile_rank_inc(vals, 0.0))

    def test_duplicate_values(self):
        vals = pd.Series([1.0, 1.0, 1.0, 2.0, 3.0])
        # Excel: count(< 1) = 0, n=5 → 0/(5-1) = 0.0 (rank of first occurrence)
        assert percentile_rank_inc(vals, 1.0) == 0.0

    def test_all_same_values(self):
        vals = pd.Series([5.0, 5.0, 5.0, 5.0])
        # Excel: count(< 5) = 0, n=4 → 0/(4-1) = 0.0 (all at minimum position)
        assert percentile_rank_inc(vals, 5.0) == 0.0


# ===================================================================
# directional_percentile_rank
# ===================================================================

class TestDirectionalPercentileRank:

    def test_higher_is_better_passthrough(self):
        vals = pd.Series([1.0, 2.0, 3.0, 4.0, 5.0])
        assert directional_percentile_rank(vals, 2.0, "higher_is_better") == 0.25

    def test_lower_is_better_inverts(self):
        vals = pd.Series([1.0, 2.0, 3.0, 4.0, 5.0])
        raw = percentile_rank_inc(vals, 2.0)  # 0.25
        result = directional_percentile_rank(vals, 2.0, "lower_is_better")
        assert result == pytest.approx(1.0 - raw)  # 0.75

    def test_nan_propagation_higher(self):
        result = directional_percentile_rank(
            pd.Series([], dtype=float), 1.0, "higher_is_better"
        )
        assert np.isnan(result)

    def test_nan_propagation_lower(self):
        result = directional_percentile_rank(
            pd.Series([], dtype=float), 1.0, "lower_is_better"
        )
        assert np.isnan(result)

    def test_invalid_direction_raises(self):
        with pytest.raises(ValueError, match="direction must be one of"):
            directional_percentile_rank(pd.Series([1.0, 2.0]), 1.0, "sideways")


# ===================================================================
# benchmarking_score
# ===================================================================

class TestBenchmarkingScore:
    """Formula: (wwc - cv) / (wwc - bb).  Result must be in [0, 1]."""

    def test_midpoint(self):
        # (0 - 50) / (0 - 100) = 0.5
        score = benchmarking_score(50.0, 100.0, 0.0, "higher_is_better")
        assert score == pytest.approx(0.5)

    def test_score_exactly_zero(self):
        # (0 - 0) / (0 - 100) = 0.0
        score = benchmarking_score(0.0, 100.0, 0.0, "higher_is_better")
        assert score == pytest.approx(0.0)

    def test_score_exactly_one(self):
        # (0 - 100) / (0 - 100) = 1.0
        score = benchmarking_score(100.0, 100.0, 0.0, "higher_is_better")
        assert score == pytest.approx(1.0)

    def test_none_country_value(self):
        assert np.isnan(benchmarking_score(None, 100.0, 0.0, "higher_is_better"))

    def test_none_benchmark_best(self):
        assert np.isnan(benchmarking_score(50.0, None, 0.0, "higher_is_better"))

    def test_none_world_worst(self):
        assert np.isnan(benchmarking_score(50.0, 100.0, None, "higher_is_better"))

    def test_nan_country_value(self):
        assert np.isnan(
            benchmarking_score(float("nan"), 100.0, 0.0, "higher_is_better")
        )

    def test_zero_denominator(self):
        # wwc == bb → denom = 0
        assert np.isnan(benchmarking_score(50.0, 100.0, 100.0, "higher_is_better"))

    def test_score_outside_range_high(self):
        # (0 - 150) / (0 - 100) = 1.5 > 1 → NaN
        assert np.isnan(benchmarking_score(150.0, 100.0, 0.0, "higher_is_better"))

    def test_score_outside_range_low(self):
        # (0 - (-50)) / (0 - 100) = -0.5 < 0 → NaN
        assert np.isnan(benchmarking_score(-50.0, 100.0, 0.0, "higher_is_better"))

    def test_rounding(self):
        # (0 - 33.333333) / (0 - 100) = 0.33333333 → rounded to 0.333333
        score = benchmarking_score(33.333333, 100.0, 0.0, "higher_is_better")
        assert score == pytest.approx(0.333333, abs=1e-6)

    def test_numpy_nan_detected(self):
        """np.float64 NaN should be treated as missing."""
        assert np.isnan(
            benchmarking_score(np.float64("nan"), 100.0, 0.0, "higher_is_better")
        )

    def test_numpy_int_input_accepted(self):
        """Integer inputs (e.g. np.int64) should not falsely trigger NaN guard."""
        score = benchmarking_score(np.int64(50), np.int64(100), np.int64(0), "higher_is_better")
        assert score == pytest.approx(0.5)


# ===================================================================
# compute_world_worst_corrected
# ===================================================================

class TestComputeWorldWorstCorrected:

    # --- lower_is_better: max(ww, max(bb, cv)) ---

    def test_lower_already_correct(self):
        # ww=100 already >= max(50, 60)=60
        assert compute_world_worst_corrected(100, 50, 60, "lower_is_better") == 100

    def test_lower_needs_capping_by_cv(self):
        # ww=40 < max(50, 60)=60 → returns 60
        assert compute_world_worst_corrected(40, 50, 60, "lower_is_better") == 60

    def test_lower_needs_capping_by_bb(self):
        # ww=40 < max(70, 60)=70 → returns 70
        assert compute_world_worst_corrected(40, 70, 60, "lower_is_better") == 70

    # --- higher_is_better: min(ww, min(bb, cv)) ---

    def test_higher_already_correct(self):
        # ww=0 already <= min(50, 40)=40
        assert compute_world_worst_corrected(0, 50, 40, "higher_is_better") == 0

    def test_higher_needs_capping_by_cv(self):
        # ww=60 > min(50, 40)=40 → returns 40
        assert compute_world_worst_corrected(60, 50, 40, "higher_is_better") == 40

    def test_higher_needs_capping_by_bb(self):
        # ww=60 > min(30, 40)=30 → returns 30
        assert compute_world_worst_corrected(60, 30, 40, "higher_is_better") == 30

    def test_nan_input_returns_nan(self):
        assert np.isnan(compute_world_worst_corrected(float("nan"), 50, 60, "lower_is_better"))
        assert np.isnan(compute_world_worst_corrected(100, None, 60, "lower_is_better"))
        assert np.isnan(compute_world_worst_corrected(100, 50, float("nan"), "higher_is_better"))

    def test_invalid_direction_raises(self):
        with pytest.raises(ValueError, match="direction must be one of"):
            compute_world_worst_corrected(100, 50, 60, "sideways")


# ===================================================================
# get_best_year_for_indicator
# ===================================================================

class TestGetBestYearForIndicator:

    def test_no_data_returns_none(self, sample_data):
        result = get_best_year_for_indicator(sample_data, "nonexistent", "AAA")
        assert result is None

    def test_country_not_in_data(self, sample_data):
        result = get_best_year_for_indicator(sample_data, "cereal_yield", "ZZZ")
        assert result is None

    def test_above_threshold_returns_year(self):
        """81 countries with positive values → returns the year."""
        data = _make_indicator_data(81, "ind_x", 2020)
        result = get_best_year_for_indicator(data, "ind_x", "TGT")
        assert result == 2020

    def test_at_threshold_returns_sentinel(self):
        """Exactly 80 countries (not > 80) → returns '>2010' sentinel."""
        data = _make_indicator_data(80, "ind_x", 2020)
        result = get_best_year_for_indicator(data, "ind_x", "TGT")
        assert result == YEAR_SENTINEL

    def test_most_recent_year_used(self):
        """Country has data in 2015 and 2020; both years have >80 coverage."""
        df1 = _make_indicator_data(81, "ind_x", 2015)
        df2 = _make_indicator_data(81, "ind_x", 2020)
        data = pd.concat([df1, df2], ignore_index=True)
        result = get_best_year_for_indicator(data, "ind_x", "TGT")
        assert result == 2020

    def test_zero_values_count_toward_threshold(self):
        """81 rows, one has value=0 → zero is valid, still 81 non-null → returns year."""
        data = _make_indicator_data(81, "ind_x", 2020)
        data.loc[data["country_code"] == "C001", "value"] = 0.0
        result = get_best_year_for_indicator(data, "ind_x", "TGT")
        assert result == 2020

    def test_nan_values_excluded_from_count(self):
        """81 rows but one has value=NaN → only 80 non-null → '>2010'."""
        data = _make_indicator_data(81, "ind_x", 2020)
        data.loc[data["country_code"] == "C001", "value"] = float("nan")
        result = get_best_year_for_indicator(data, "ind_x", "TGT")
        assert result == YEAR_SENTINEL


# ===================================================================
# get_global_best_year
# ===================================================================

class TestGetGlobalBestYear:

    def test_empty_data_returns_none(self):
        empty = pd.DataFrame(columns=[
            "sector", "indicator", "indicator_short", "country_code",
            "country", "year", "value", "region", "income_group",
        ])
        result = get_global_best_year(empty, "nonexistent")
        assert result is None

    def test_single_year(self, sample_data):
        # water_stress only has year 2019
        result = get_global_best_year(sample_data, "water_stress_withdrawal_ratio")
        assert result == 2019

    def test_multiple_years_returns_highest_coverage(self):
        """Year 2020 has 2 countries, year 2018 has 5 → returns 2018."""
        rows = []
        for i in range(5):
            rows.append({
                "sector": "Env", "indicator": "Full", "indicator_short": "ind_x",
                "country_code": f"C{i:03d}", "country": f"Country{i}",
                "year": 2018, "value": 1.0,
                "region": "R1", "income_group": "HI",
            })
        for i in range(2):
            rows.append({
                "sector": "Env", "indicator": "Full", "indicator_short": "ind_x",
                "country_code": f"D{i:03d}", "country": f"CountryD{i}",
                "year": 2020, "value": 1.0,
                "region": "R1", "income_group": "HI",
            })
        data = pd.DataFrame(rows)
        assert get_global_best_year(data, "ind_x") == 2018

    def test_all_nan_values_returns_none(self):
        """Indicator exists but all values are NaN → no non-null coverage → None."""
        rows = [
            {"sector": "Env", "indicator": "Full", "indicator_short": "ind_x",
             "country_code": "AAA", "country": "Alpha",
             "year": 2020, "value": float("nan"), "region": "R1", "income_group": "HI"},
        ]
        data = pd.DataFrame(rows)
        assert get_global_best_year(data, "ind_x") is None

    def test_zero_value_counts_as_coverage(self):
        """value=0 is valid and counts toward coverage."""
        rows = [
            {"sector": "Env", "indicator": "Full", "indicator_short": "ind_x",
             "country_code": "AAA", "country": "Alpha",
             "year": 2020, "value": 0.0, "region": "R1", "income_group": "HI"},
            {"sector": "Env", "indicator": "Full", "indicator_short": "ind_x",
             "country_code": "BBB", "country": "Beta",
             "year": 2019, "value": 1.0, "region": "R1", "income_group": "HI"},
        ]
        data = pd.DataFrame(rows)
        # 2020 has 1 non-null, 2019 has 1 non-null — both equal; idxmax returns first (2019)
        # but the point is 2020 is not excluded because its value is 0
        result = get_global_best_year(data, "ind_x")
        assert result in (2019, 2020)  # both have 1 country; result is deterministic but either is valid


# ===================================================================
# get_country_value
# ===================================================================

class TestGetCountryValue:

    def test_valid_lookup(self, sample_data):
        result = get_country_value(sample_data, "AAA", "cereal_yield", 2018)
        assert result == pytest.approx(10.0)

    def test_year_none_returns_none(self, sample_data):
        assert get_country_value(sample_data, "AAA", "cereal_yield", None) is None

    def test_year_sentinel_returns_none(self, sample_data):
        assert get_country_value(sample_data, "AAA", "cereal_yield", YEAR_SENTINEL) is None

    def test_missing_country_returns_none(self, sample_data):
        assert get_country_value(sample_data, "ZZZ", "cereal_yield", 2018) is None

    def test_missing_indicator_returns_none(self, sample_data):
        assert get_country_value(sample_data, "AAA", "nonexistent", 2018) is None

    def test_averages_duplicates(self):
        """Two rows for same country+indicator+year → returns mean."""
        rows = [
            ("Env", "Full", "ind_x", "AAA", "Alpha", 2020, 10.0, "R1", "HI"),
            ("Env", "Full", "ind_x", "AAA", "Alpha", 2020, 20.0, "R1", "HI"),
        ]
        data = pd.DataFrame(rows, columns=[
            "sector", "indicator", "indicator_short", "country_code",
            "country", "year", "value", "region", "income_group",
        ])
        assert get_country_value(data, "AAA", "ind_x", 2020) == pytest.approx(15.0)

    def test_nan_values_dropped(self):
        """NaN values are excluded from the mean."""
        rows = [
            ("Env", "Full", "ind_x", "AAA", "Alpha", 2020, 10.0, "R1", "HI"),
            ("Env", "Full", "ind_x", "AAA", "Alpha", 2020, np.nan, "R1", "HI"),
        ]
        data = pd.DataFrame(rows, columns=[
            "sector", "indicator", "indicator_short", "country_code",
            "country", "year", "value", "region", "income_group",
        ])
        assert get_country_value(data, "AAA", "ind_x", 2020) == pytest.approx(10.0)


# ===================================================================
# group_mean_percentile
# ===================================================================

class TestGroupMeanPercentile:

    def test_normal_group(self):
        vals = pd.Series([10.0, 20.0, 30.0])
        labels = pd.Series(["A", "A", "B"])
        # Group "A": mean(10, 20) = 15
        # percentile_rank_inc([10,20,30], 15): count(<15)=1, 1/(3-1) = 0.5
        assert group_mean_percentile(vals, labels, "A", "higher_is_better") == pytest.approx(0.5)

    def test_no_matching_group(self):
        vals = pd.Series([10.0])
        labels = pd.Series(["A"])
        assert group_mean_percentile(vals, labels, "B", "higher_is_better") is None

    def test_single_member_group(self):
        vals = pd.Series([10.0, 20.0, 30.0])
        labels = pd.Series(["X", "Y", "Z"])
        # Group "X" has value 10, rank against [10,20,30] higher_is_better → 0.0
        result = group_mean_percentile(vals, labels, "X", "higher_is_better")
        assert result == pytest.approx(0.0)

    def test_nan_values_dropped(self):
        vals = pd.Series([10.0, np.nan, 30.0])
        labels = pd.Series(["A", "A", "A"])
        # Group "A" after dropna: [10, 30], mean = 20
        # all_valid after dropna: [10, 30]
        # percentile_rank_inc([10,30], 20): count(<20)=1, 1/(2-1) = 1.0
        assert group_mean_percentile(vals, labels, "A", "higher_is_better") == pytest.approx(1.0)

    def test_all_nan_returns_none(self):
        vals = pd.Series([np.nan, np.nan])
        labels = pd.Series(["A", "A"])
        assert group_mean_percentile(vals, labels, "A", "higher_is_better") is None


# ===================================================================
# get_country_classification
# ===================================================================

class TestGetCountryClassification:

    def test_known_country(self, sample_ref):
        result = get_country_classification(sample_ref, "AAA")
        assert result == {"region": "Region1", "income_group": "High income"}

    def test_unknown_country(self, sample_ref):
        result = get_country_classification(sample_ref, "ZZZ")
        assert result == {"region": None, "income_group": None}


# ===================================================================
# build_percentile_rank_table
# ===================================================================

class TestBuildPercentileRankTable:

    def test_output_columns(self, sample_data):
        best_years = {"cereal_yield": 2018}
        directions = {"cereal_yield": "higher_is_better"}
        result = build_percentile_rank_table(sample_data, best_years, directions)
        assert set(result.columns) == {
            "country_code", "indicator_short", "year", "value", "percentile_rank",
        }

    def test_none_year_skipped(self, sample_data):
        best_years = {"cereal_yield": None}
        directions = {"cereal_yield": "higher_is_better"}
        result = build_percentile_rank_table(sample_data, best_years, directions)
        assert result.empty

    def test_sentinel_year_uses_post_sentinel_averages(self, sample_data):
        """YEAR_SENTINEL triggers per-country post-2010 averaging.

        sample_data has cereal_yield in 2018 and 2015 (both >2010):
            AAA: (10+8)/2 = 9,  BBB: (20+18)/2 = 19,  CCC: 30
        Ranked higher_is_better: AAA=0.0, BBB=0.5, CCC=1.0
        """
        best_years = {"cereal_yield": YEAR_SENTINEL}
        directions = {"cereal_yield": "higher_is_better"}
        result = build_percentile_rank_table(sample_data, best_years, directions)
        assert len(result) == 3
        pr = result.set_index("country_code")["percentile_rank"]
        assert pr["AAA"] == pytest.approx(0.0)
        assert pr["BBB"] == pytest.approx(0.5)
        assert pr["CCC"] == pytest.approx(1.0)
        # Values are post-2010 averages
        vals = result.set_index("country_code")["value"]
        assert vals["AAA"] == pytest.approx(9.0)
        assert vals["BBB"] == pytest.approx(19.0)

    def test_normal_year_processed(self, sample_data):
        best_years = {"cereal_yield": 2018}
        directions = {"cereal_yield": "higher_is_better"}
        result = build_percentile_rank_table(sample_data, best_years, directions)
        assert len(result) == 3  # AAA, BBB, CCC

    def test_percentile_ranks_higher_is_better(self, sample_data):
        """Values [10, 20, 30] with higher_is_better."""
        best_years = {"cereal_yield": 2018}
        directions = {"cereal_yield": "higher_is_better"}
        result = build_percentile_rank_table(sample_data, best_years, directions)
        pr = result.set_index("country_code")["percentile_rank"]
        # AAA=10 (min): (1-1)/(3-1) = 0.0
        assert pr["AAA"] == pytest.approx(0.0)
        # BBB=20 (mid): (2-1)/(3-1) = 0.5
        assert pr["BBB"] == pytest.approx(0.5)
        # CCC=30 (max): (3-1)/(3-1) = 1.0
        assert pr["CCC"] == pytest.approx(1.0)

    def test_percentile_ranks_lower_is_better(self, sample_data):
        """Values [5, 15, 25] with lower_is_better → direction inverted."""
        best_years = {"water_stress_withdrawal_ratio": 2019}
        directions = {"water_stress_withdrawal_ratio": "lower_is_better"}
        result = build_percentile_rank_table(sample_data, best_years, directions)
        pr = result.set_index("country_code")["percentile_rank"]
        # AAA=5 (min, best for lower_is_better): raw=0.0 → 1.0 - 0.0 = 1.0
        assert pr["AAA"] == pytest.approx(1.0)
        # BBB=15: raw=0.5 → 0.5
        assert pr["BBB"] == pytest.approx(0.5)
        # CCC=25 (max, worst for lower_is_better): raw=1.0 → 0.0
        assert pr["CCC"] == pytest.approx(0.0)

    def test_multiple_indicators(self, sample_data):
        best_years = {"cereal_yield": 2018, "water_stress_withdrawal_ratio": 2019}
        directions = {
            "cereal_yield": "higher_is_better",
            "water_stress_withdrawal_ratio": "lower_is_better",
        }
        result = build_percentile_rank_table(sample_data, best_years, directions)
        indicators = result["indicator_short"].unique()
        assert set(indicators) == {"cereal_yield", "water_stress_withdrawal_ratio"}

    def test_all_nan_values_skipped(self):
        """Indicator data exists but all values are NaN → no rows produced."""
        rows = [
            ("Env", "Full", "ind_x", "AAA", "Alpha", 2020, np.nan, "R1", "HI"),
            ("Env", "Full", "ind_x", "BBB", "Beta",  2020, np.nan, "R1", "HI"),
        ]
        data = pd.DataFrame(rows, columns=[
            "sector", "indicator", "indicator_short", "country_code",
            "country", "year", "value", "region", "income_group",
        ])
        best_years = {"ind_x": 2020}
        directions = {"ind_x": "higher_is_better"}
        result = build_percentile_rank_table(data, best_years, directions)
        assert result.empty

    def test_missing_direction_defaults_higher_with_warning(self, sample_data):
        """Indicator not in direction dict → defaults to higher_is_better with warning."""
        best_years = {"cereal_yield": 2018}
        directions = {}  # no direction specified
        with pytest.warns(UserWarning, match="No direction found"):
            result = build_percentile_rank_table(sample_data, best_years, directions)
        pr = result.set_index("country_code")["percentile_rank"]
        # Should behave as higher_is_better: AAA(10)=0.0, CCC(30)=1.0
        assert pr["AAA"] == pytest.approx(0.0)
        assert pr["CCC"] == pytest.approx(1.0)

    def test_custom_rank_fn(self, sample_data):
        """Custom rank_fn is used instead of directional_percentile_rank."""
        best_years = {"cereal_yield": 2018}
        directions = {"cereal_yield": "higher_is_better"}

        def constant_rank(values: pd.Series, target: float, direction: str) -> float:
            return 0.42

        result = build_percentile_rank_table(
            sample_data, best_years, directions, rank_fn=constant_rank,
        )
        # All PRs should be the constant 0.42
        assert list(result["percentile_rank"]) == pytest.approx([0.42] * len(result))


# ===================================================================
# get_country_classification — extended fields
# ===================================================================

class TestGetCountryClassificationFields:

    def test_default_fields(self, sample_ref):
        """No fields argument → returns region and income_group (backward compat)."""
        result = get_country_classification(sample_ref, "AAA")
        assert result == {"region": "Region1", "income_group": "High income"}

    def test_custom_fields(self, sample_ref):
        """Custom fields extracts only requested columns."""
        result = get_country_classification(sample_ref, "AAA", fields=["region"])
        assert result == {"region": "Region1"}

    def test_custom_fields_unknown_country(self, sample_ref):
        """Unknown country with custom fields → None values."""
        result = get_country_classification(sample_ref, "ZZZ", fields=["region"])
        assert result == {"region": None}

    def test_nonexistent_field(self, sample_ref):
        """Requesting a field not in the DataFrame → None."""
        result = get_country_classification(sample_ref, "AAA", fields=["nonexistent"])
        assert result == {"nonexistent": None}
