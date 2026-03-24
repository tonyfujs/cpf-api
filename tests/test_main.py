"""
Unit tests for main.py — FastAPI endpoints and _serialize helper.

Module-level data loading is patched to avoid Excel dependency.
"""

import importlib
import sys
import numpy as np
import pandas as pd
import pytest
from unittest.mock import patch, MagicMock


# ---------------------------------------------------------------------------
# Helpers to import main.py with patched loaders
# ---------------------------------------------------------------------------

def _make_analysis_data():
    """Build analysis data inline (same as analysis_data fixture)."""
    rows = [
        ("Agriculture", "Cereal yield (kg per hectare)", "cereal_yield",
         "PER", "Peru", 2018, 4000.0, "Latin America & Caribbean", "Upper middle income"),
        ("Agriculture", "Cereal yield (kg per hectare)", "cereal_yield",
         "KEN", "Kenya", 2018, 1500.0, "Sub-Saharan Africa", "Low income"),
        ("Agriculture", "Cereal yield (kg per hectare)", "cereal_yield",
         "COL", "Colombia", 2018, 4500.0, "Latin America & Caribbean", "Upper middle income"),
        ("Agriculture", "Cereal yield (kg per hectare)", "cereal_yield",
         "TZA", "Tanzania", 2018, 1200.0, "Sub-Saharan Africa", "Low income"),
        ("Agriculture", "Cereal yield (kg per hectare)", "cereal_yield",
         "PER", "Peru", 2015, 3800.0, "Latin America & Caribbean", "Upper middle income"),
        ("Agriculture", "Cereal yield (kg per hectare)", "cereal_yield",
         "KEN", "Kenya", 2015, 1400.0, "Sub-Saharan Africa", "Low income"),
        ("Water", "Level of water stress: freshwater withdrawal as a proportion of available freshwater resources",
         "water_stress_withdrawal_ratio",
         "PER", "Peru", 2019, 1.5, "Latin America & Caribbean", "Upper middle income"),
        ("Water", "Level of water stress: freshwater withdrawal as a proportion of available freshwater resources",
         "water_stress_withdrawal_ratio",
         "KEN", "Kenya", 2019, 8.0, "Sub-Saharan Africa", "Low income"),
        ("Water", "Level of water stress: freshwater withdrawal as a proportion of available freshwater resources",
         "water_stress_withdrawal_ratio",
         "COL", "Colombia", 2019, 1.0, "Latin America & Caribbean", "Upper middle income"),
        ("Water", "Level of water stress: freshwater withdrawal as a proportion of available freshwater resources",
         "water_stress_withdrawal_ratio",
         "TZA", "Tanzania", 2019, 6.0, "Sub-Saharan Africa", "Low income"),
    ]
    return pd.DataFrame(rows, columns=[
        "sector", "indicator", "indicator_short", "country_code",
        "country", "year", "value", "region", "income_group",
    ])


def _make_analysis_ref():
    return pd.DataFrame([
        {"country_code": "PER", "country_name": "Peru",
         "region": "Latin America & Caribbean", "income_group": "Upper middle income"},
        {"country_code": "KEN", "country_name": "Kenya",
         "region": "Sub-Saharan Africa", "income_group": "Low income"},
        {"country_code": "COL", "country_name": "Colombia",
         "region": "Latin America & Caribbean", "income_group": "Upper middle income"},
        {"country_code": "TZA", "country_name": "Tanzania",
         "region": "Sub-Saharan Africa", "income_group": "Low income"},
    ])


@pytest.fixture(scope="module")
def main_module():
    """
    Import main.py with patched loaders so it never touches the Excel file.

    Patches load_data, load_indicator_selection, and load_aggregation_exclusions
    at the data_inputs level before (re)importing main.
    """
    data = _make_analysis_data()
    ref = _make_analysis_ref()

    with patch("src.data_inputs.load_raw_data", return_value=data), \
         patch("src.data_inputs.load_country_reference", return_value=ref), \
         patch("src.data_inputs.yaml.safe_load", return_value={
             "Agriculture": ["cereal_yield"],
             "Water": ["water_stress_withdrawal_ratio"],
         }), \
         patch("builtins.open", MagicMock()):

        # Force reimport of main so module-level code runs with patches
        if "main" in sys.modules:
            del sys.modules["main"]
        mod = importlib.import_module("main")
        # Override module-level vars directly for clarity
        mod._data = data
        mod._ref = ref
        mod._indicators = ["cereal_yield", "water_stress_withdrawal_ratio"]
        mod._aggregation_exclusions = set()
        yield mod


@pytest.fixture
def client(main_module):
    from fastapi.testclient import TestClient
    return TestClient(main_module.app)


# ===================================================================
# _serialize helper
# ===================================================================

class TestSerialize:

    @pytest.fixture(autouse=True)
    def _get_serialize(self, main_module):
        self._serialize = main_module._serialize

    def test_nan_float(self):
        assert self._serialize(float("nan")) is None

    def test_normal_float(self):
        assert self._serialize(3.14) == 3.14

    def test_numpy_int(self):
        result = self._serialize(np.int64(42))
        assert result == 42
        assert isinstance(result, int)

    def test_numpy_float(self):
        result = self._serialize(np.float64(2.5))
        assert result == 2.5
        assert isinstance(result, float)

    def test_numpy_float_nan(self):
        assert self._serialize(np.float64("nan")) is None

    def test_dict_recursive(self):
        result = self._serialize({"a": np.int64(1), "b": float("nan")})
        assert result == {"a": 1, "b": None}

    def test_list_recursive(self):
        result = self._serialize([np.int64(1), float("nan"), "hello"])
        assert result == [1, None, "hello"]

    def test_dataframe_conversion(self):
        df = pd.DataFrame([{"x": np.int64(1), "y": 2.0}])
        result = self._serialize(df)
        assert result == [{"x": 1, "y": 2.0}]

    def test_string_passthrough(self):
        assert self._serialize("hello") == "hello"

    def test_none_passthrough(self):
        assert self._serialize(None) is None


# ===================================================================
# API endpoint tests
# ===================================================================

class TestGetDataEndpoint:

    def test_returns_200(self, client):
        resp = client.get("/get_data", params={"country": "PER", "benchmark": "income_group"})
        assert resp.status_code == 200

    def test_response_has_four_keys(self, client):
        resp = client.get("/get_data", params={"country": "PER", "benchmark": "income_group"})
        data = resp.json()
        assert set(data.keys()) == {"tables", "bar_chart", "bar_chart_sector_means", "graphs"}

    def test_invalid_benchmark_returns_422(self, client):
        resp = client.get("/get_data", params={"country": "PER", "benchmark": "invalid"})
        assert resp.status_code == 422

    def test_unknown_country_returns_404(self, client):
        resp = client.get("/get_data", params={"country": "ZZZ", "benchmark": "income_group"})
        assert resp.status_code == 404

    def test_region_benchmark(self, client):
        resp = client.get("/get_data", params={"country": "PER", "benchmark": "region"})
        assert resp.status_code == 200

    def test_response_values_are_json_safe(self, client):
        """No NaN or numpy types should leak into JSON response."""
        resp = client.get("/get_data", params={"country": "PER", "benchmark": "income_group"})
        assert resp.status_code == 200
        data = resp.json()
        assert isinstance(data, dict)

    def test_missing_country_param_returns_422(self, client):
        resp = client.get("/get_data", params={"benchmark": "income_group"})
        assert resp.status_code == 422


class TestIndicatorsEndpoint:

    def test_returns_200(self, client):
        resp = client.get("/indicators")
        assert resp.status_code == 200

    def test_returns_list_of_records(self, client):
        resp = client.get("/indicators")
        data = resp.json()
        assert isinstance(data, list)
        if data:
            assert "short_name" in data[0]
            assert "full_name" in data[0]
            assert "sub_category" in data[0]

    def test_only_selected_indicators(self, client):
        resp = client.get("/indicators")
        data = resp.json()
        names = {r["short_name"] for r in data}
        assert names == {"cereal_yield", "water_stress_withdrawal_ratio"}


class TestRegionsEndpoint:

    def test_returns_200(self, client):
        resp = client.get("/regions")
        assert resp.status_code == 200

    def test_returns_list_with_region_fields(self, client):
        resp = client.get("/regions")
        data = resp.json()
        assert isinstance(data, list)
        assert len(data) == 8
        assert "region_id" in data[0]
        assert "region_name" in data[0]
