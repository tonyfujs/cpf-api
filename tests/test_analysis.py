"""Tests for src/analysis.py — preprocess_data orchestration."""

import numpy as np
import pandas as pd
import pytest

import src.utils
from src.analysis import preprocess_data


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

_INDICATORS = ["cereal_yield", "water_stress_withdrawal_ratio"]


@pytest.fixture(autouse=True)
def _low_country_threshold(monkeypatch):
    """Patch MIN_COUNTRIES_FOR_LATEST to 2 so the small 4-country fixture
    exceeds the threshold and get_best_year_for_indicator returns an actual
    year instead of the ">2010" sentinel."""
    monkeypatch.setattr(src.utils, "MIN_COUNTRIES_FOR_LATEST", 2)


def _run(analysis_data, analysis_ref, indicator_metadata, **overrides):
    """Convenience wrapper that calls preprocess_data with defaults."""
    kwargs = dict(
        data=analysis_data,
        ref=analysis_ref,
        country_code="PER",
        indicators=_INDICATORS,
        indicator_metadata=indicator_metadata,
        aggregation_exclusions=set(),
    )
    kwargs.update(overrides)
    return preprocess_data(**kwargs)


# ---------------------------------------------------------------------------
# TestPreprocessDataKeys
# ---------------------------------------------------------------------------

class TestPreprocessDataValidation:

    def test_unknown_indicator_raises(self, analysis_data, analysis_ref, indicator_metadata):
        with pytest.raises(ValueError, match="Indicators not found in data"):
            _run(
                analysis_data, analysis_ref, indicator_metadata,
                indicators=["nonexistent_indicator"],
            )

    def test_mixed_unknown_and_valid_raises(self, analysis_data, analysis_ref, indicator_metadata):
        with pytest.raises(ValueError, match="Indicators not found in data"):
            _run(
                analysis_data, analysis_ref, indicator_metadata,
                indicators=["cereal_yield", "nonexistent_indicator"],
            )


class TestPreprocessDataKeys:
    def test_returns_four_keys(self, analysis_data, analysis_ref, indicator_metadata):
        result = _run(analysis_data, analysis_ref, indicator_metadata)
        assert set(result.keys()) == {
            "values", "percentile_rank", "percentile_rank_sector_mean", "distance",
        }


# ---------------------------------------------------------------------------
# TestValuesOutput
# ---------------------------------------------------------------------------

class TestValuesOutput:
    def _values(self, analysis_data, analysis_ref, indicator_metadata, **kw):
        return _run(analysis_data, analysis_ref, indicator_metadata, **kw)["values"]

    def test_one_row_per_indicator(self, analysis_data, analysis_ref, indicator_metadata):
        df = self._values(analysis_data, analysis_ref, indicator_metadata)
        assert len(df) == 2

    def test_columns(self, analysis_data, analysis_ref, indicator_metadata):
        df = self._values(analysis_data, analysis_ref, indicator_metadata)
        expected_cols = {
            "sector", "indicator_short", "indicator_full", "label",
            "direction", "country_best_year", "country_value",
            "group_mean_income_group", "group_mean_region",
        }
        assert expected_cols == set(df.columns)

    def test_country_value_present(self, analysis_data, analysis_ref, indicator_metadata):
        df = self._values(analysis_data, analysis_ref, indicator_metadata)
        ws_row = df[df["indicator_short"] == "water_stress_withdrawal_ratio"]
        assert not ws_row.empty
        assert ws_row.iloc[0]["country_value"] is not None
        assert not pd.isna(ws_row.iloc[0]["country_value"])

    def test_both_group_means_present(self, analysis_data, analysis_ref, indicator_metadata):
        df = self._values(analysis_data, analysis_ref, indicator_metadata)
        for _, row in df.iterrows():
            assert row["group_mean_income_group"] is not None
            assert row["group_mean_region"] is not None


# ---------------------------------------------------------------------------
# TestPercentileRankOutput
# ---------------------------------------------------------------------------

class TestPercentileRankOutput:
    def _pr(self, analysis_data, analysis_ref, indicator_metadata, **kw):
        return _run(analysis_data, analysis_ref, indicator_metadata, **kw)["percentile_rank"]

    def test_has_country_best_year(self, analysis_data, analysis_ref, indicator_metadata):
        df = self._pr(analysis_data, analysis_ref, indicator_metadata)
        assert "country_best_year" in df.columns
        # country_best_year should be an integer (focal country's best year)
        for val in df["country_best_year"]:
            assert isinstance(val, (int, np.integer))

    def test_has_direction_and_sub_category(self, analysis_data, analysis_ref, indicator_metadata):
        df = self._pr(analysis_data, analysis_ref, indicator_metadata)
        assert "direction" in df.columns
        assert "sub_category" in df.columns
        for _, row in df.iterrows():
            assert row["direction"] in {"higher_is_better", "lower_is_better"}
            assert row["sub_category"] is not None

    def test_has_income_group_columns(self, analysis_data, analysis_ref, indicator_metadata):
        df = self._pr(analysis_data, analysis_ref, indicator_metadata)
        for col in ["mean_pr_HIC", "mean_pr_LMC", "mean_pr_UMC", "mean_pr_LIC"]:
            assert col in df.columns

    def test_has_region_column(self, analysis_data, analysis_ref, indicator_metadata):
        # PER is in Latin America & Caribbean → abbreviation LCN
        df = self._pr(analysis_data, analysis_ref, indicator_metadata)
        assert "mean_pr_LCN" in df.columns


# ---------------------------------------------------------------------------
# TestPercentileRankSectorMeanOutput
# ---------------------------------------------------------------------------

class TestPercentileRankSectorMeanOutput:
    def _sector_means(self, analysis_data, analysis_ref, indicator_metadata, **kw):
        return _run(analysis_data, analysis_ref, indicator_metadata, **kw)["percentile_rank_sector_mean"]

    def test_one_row_per_sector(self, analysis_data, analysis_ref, indicator_metadata):
        df = self._sector_means(analysis_data, analysis_ref, indicator_metadata)
        # 2 indicators in 2 sectors → 2 rows
        assert len(df) == 2

    def test_has_pr_columns(self, analysis_data, analysis_ref, indicator_metadata):
        df = self._sector_means(analysis_data, analysis_ref, indicator_metadata)
        assert "country_pr" in df.columns
        assert "mean_pr_LCN" in df.columns

    def test_values_scaled_0_to_100(self, analysis_data, analysis_ref, indicator_metadata):
        df = self._sector_means(analysis_data, analysis_ref, indicator_metadata)
        for col in ["country_pr", "mean_pr_LCN"]:
            if col in df.columns:
                vals = pd.to_numeric(df[col], errors="coerce").dropna()
                assert (vals >= 0).all()
                assert (vals <= 100).all()

    def test_aggregation_exclusions_applied(self, analysis_data, analysis_ref, indicator_metadata):
        # Exclude cereal_yield → no Agriculture row
        df = self._sector_means(
            analysis_data, analysis_ref, indicator_metadata,
            aggregation_exclusions={"cereal_yield"},
        )
        assert "Agriculture" not in df["sector"].values


# ---------------------------------------------------------------------------
# TestDistanceOutput
# ---------------------------------------------------------------------------

class TestDistanceOutput:
    def _distance(self, analysis_data, analysis_ref, indicator_metadata, **kw):
        return _run(analysis_data, analysis_ref, indicator_metadata, **kw)["distance"]

    def test_long_format_two_rows_per_indicator(self, analysis_data, analysis_ref, indicator_metadata):
        df = self._distance(analysis_data, analysis_ref, indicator_metadata)
        # 2 indicators × 2 benchmark types = 4 rows
        assert len(df) == 4

    def test_columns(self, analysis_data, analysis_ref, indicator_metadata):
        df = self._distance(analysis_data, analysis_ref, indicator_metadata)
        expected_cols = {
            "sector", "indicator_short", "indicator_full", "label",
            "direction", "sub_category", "benchmark_type", "benchmark_score",
        }
        assert expected_cols == set(df.columns)

    def test_benchmark_score_in_range(self, analysis_data, analysis_ref, indicator_metadata):
        df = self._distance(analysis_data, analysis_ref, indicator_metadata)
        for score in df["benchmark_score"]:
            if not pd.isna(score):
                assert 0.0 <= score <= 1.0


# ---------------------------------------------------------------------------
# TestInxExclusion — INX must never be a peer group
# ---------------------------------------------------------------------------

class TestInxExclusion:
    """
    Rule A: INX is never emitted as a peer-group column (no mean_pr_INX).
    Rule B: When the focal country's income group is INX, income-group
            aggregates for that country are None.
    """

    def _run_inx(self, data, ref, indicator_metadata, country_code):
        return preprocess_data(
            data=data,
            ref=ref,
            country_code=country_code,
            indicators=_INDICATORS,
            indicator_metadata=indicator_metadata,
            aggregation_exclusions=set(),
        )

    # --- Rule A: no mean_pr_INX column anywhere ---

    def test_percentile_rank_has_no_inx_column(
        self, analysis_data_with_inx, analysis_ref_with_inx, indicator_metadata,
    ):
        """Non-INX focal country, INX peer present in data. No mean_pr_INX column."""
        result = self._run_inx(
            analysis_data_with_inx, analysis_ref_with_inx, indicator_metadata, "PER",
        )
        assert "mean_pr_INX" not in result["percentile_rank"].columns

    def test_sector_mean_has_no_inx_column(
        self, analysis_data_with_inx, analysis_ref_with_inx, indicator_metadata,
    ):
        result = self._run_inx(
            analysis_data_with_inx, analysis_ref_with_inx, indicator_metadata, "PER",
        )
        assert "mean_pr_INX" not in result["percentile_rank_sector_mean"].columns

    # --- Rule B: INX focal country → income-group aggregates are None ---

    def test_inx_focal_values_group_mean_income_group_is_none(
        self, analysis_data_with_inx, analysis_ref_with_inx, indicator_metadata,
    ):
        result = self._run_inx(
            analysis_data_with_inx, analysis_ref_with_inx, indicator_metadata, "ETH",
        )
        df = result["values"]
        for _, row in df.iterrows():
            assert row["group_mean_income_group"] is None
        # Region mean is unaffected
        for _, row in df.iterrows():
            assert row["group_mean_region"] is not None

    def test_inx_focal_distance_income_group_score_is_none(
        self, analysis_data_with_inx, analysis_ref_with_inx, indicator_metadata,
    ):
        result = self._run_inx(
            analysis_data_with_inx, analysis_ref_with_inx, indicator_metadata, "ETH",
        )
        df = result["distance"]
        ig_rows = df[df["benchmark_type"] == "income_group"]
        assert not ig_rows.empty
        # pandas coerces Python None to NaN in numeric columns; both serialize
        # to JSON null via main._serialize, so use pd.isna at the DataFrame level.
        for score in ig_rows["benchmark_score"]:
            assert pd.isna(score)
        # Region rows remain present (schema unchanged)
        region_rows = df[df["benchmark_type"] == "region"]
        assert len(region_rows) == len(_INDICATORS)

    def test_inx_focal_distance_schema_uniform(
        self, analysis_data_with_inx, analysis_ref_with_inx, indicator_metadata,
    ):
        """Schema must be uniform: still 2 rows per indicator for an INX country."""
        result = self._run_inx(
            analysis_data_with_inx, analysis_ref_with_inx, indicator_metadata, "ETH",
        )
        df = result["distance"]
        assert len(df) == len(_INDICATORS) * 2


# ---------------------------------------------------------------------------
# most_recent: the country's latest year, never the ">2010" average
# ---------------------------------------------------------------------------

class TestMostRecent:

    def test_flagged_indicator_uses_latest_year_below_threshold(
        self, analysis_data, analysis_ref, indicator_metadata, monkeypatch,
    ):
        # Restore the 80-country rule: 4 countries never pass it.
        monkeypatch.setattr(src.utils, "MIN_COUNTRIES_FOR_LATEST", 80)
        metadata = {
            **indicator_metadata,
            "cereal_yield": {**indicator_metadata["cereal_yield"], "most_recent": True},
        }
        result = _run(analysis_data, analysis_ref, metadata)

        values = result["values"].set_index("indicator_short")
        assert values.loc["cereal_yield", "country_best_year"] == 2018
        assert values.loc["cereal_yield", "country_value"] == pytest.approx(4000.0)  # not 3900
        assert values.loc["cereal_yield", "group_mean_region"] == pytest.approx(4250.0)
        pr = result["percentile_rank"].set_index("indicator_short")
        assert pr.loc["cereal_yield", "country_best_year"] == 2018
        # Unflagged indicators keep the 80-country rule.
        assert values.loc["water_stress_withdrawal_ratio", "country_best_year"] == ">2010"
