"""
Unit tests for src/dev.py — development comparison utility.
"""

import numpy as np
import pandas as pd
import pytest

from src.dev import compare_graphs_results


class TestCompareGraphsResults:

    @pytest.fixture
    def graphs_df(self):
        """Sample graphs output from preprocess_data()."""
        return pd.DataFrame([
            {
                "sector": "Agriculture",
                "indicator_full": "Cereal yield (kg per hectare)",
                "indicator_short": "cereal_yield",
                "direction": "higher_is_better",
                "benchmarking_score": 0.5,
                "percentile_rank": 50.0,
            },
            {
                "sector": "Water",
                "indicator_full": "Water stress",
                "indicator_short": "water_stress_withdrawal_ratio",
                "direction": "lower_is_better",
                "benchmarking_score": 0.8,
                "percentile_rank": 75.0,
            },
        ])

    def _write_ref_csv(self, tmp_path, rows):
        """Helper to write a reference CSV file."""
        df = pd.DataFrame(rows)
        path = tmp_path / "ref.csv"
        df.to_csv(path, index=False)
        return str(path)

    def test_basic_comparison(self, tmp_path, graphs_df):
        ref_path = self._write_ref_csv(tmp_path, [
            {"indicator_short": "cereal_yield",
             "benchmarking_score": 0.6, "percentile_rank": 55.0},
            {"indicator_short": "water_stress_withdrawal_ratio",
             "benchmarking_score": 0.8, "percentile_rank": 75.0},
        ])
        result = compare_graphs_results(graphs_df, ref_path)
        assert "benchmarking_score_diff" in result.columns
        assert "percentile_rank_diff" in result.columns
        # cereal_yield: 0.5 - 0.6 = -0.1
        cy_row = result[result["indicator_short"] == "cereal_yield"].iloc[0]
        assert cy_row["benchmarking_score_diff"] == pytest.approx(-0.1)
        assert cy_row["percentile_rank_diff"] == pytest.approx(-5.0)

    def test_exact_match_zero_diff(self, tmp_path, graphs_df):
        ref_path = self._write_ref_csv(tmp_path, [
            {"indicator_short": "cereal_yield",
             "benchmarking_score": 0.5, "percentile_rank": 50.0},
            {"indicator_short": "water_stress_withdrawal_ratio",
             "benchmarking_score": 0.8, "percentile_rank": 75.0},
        ])
        result = compare_graphs_results(graphs_df, ref_path)
        assert all(result["benchmarking_score_diff"].abs() < 1e-9)
        assert all(result["percentile_rank_diff"].abs() < 1e-9)

    def test_outer_merge_includes_unmatched(self, tmp_path, graphs_df):
        """Reference has an indicator not in graphs → appears with NaN diffs."""
        ref_path = self._write_ref_csv(tmp_path, [
            {"indicator_short": "cereal_yield",
             "benchmarking_score": 0.5, "percentile_rank": 50.0},
            {"indicator_short": "ocean_health_index",
             "benchmarking_score": 0.9, "percentile_rank": 90.0},
        ])
        result = compare_graphs_results(graphs_df, ref_path)
        indicators = set(result["indicator_short"])
        assert "ocean_health_index" in indicators
        assert "water_stress_withdrawal_ratio" in indicators

    def test_sorted_by_sector_and_indicator(self, tmp_path, graphs_df):
        ref_path = self._write_ref_csv(tmp_path, [
            {"indicator_short": "cereal_yield",
             "benchmarking_score": 0.5, "percentile_rank": 50.0},
            {"indicator_short": "water_stress_withdrawal_ratio",
             "benchmarking_score": 0.8, "percentile_rank": 75.0},
        ])
        result = compare_graphs_results(graphs_df, ref_path)
        # Agriculture comes before Water alphabetically
        sectors = result["sector"].dropna().tolist()
        assert sectors == sorted(sectors)

    def test_whitespace_in_column_names(self, tmp_path, graphs_df):
        """Reference CSV with whitespace/casing in column names → normalised."""
        path = tmp_path / "ref.csv"
        path.write_text(
            " Indicator_Short , Benchmarking_Score , Percentile_Rank \n"
            "cereal_yield,0.5,50.0\n"
            "water_stress_withdrawal_ratio,0.8,75.0\n"
        )
        result = compare_graphs_results(graphs_df, str(path))
        assert "benchmarking_score_diff" in result.columns
