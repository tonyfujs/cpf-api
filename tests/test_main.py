"""
Unit tests for main.py — FastAPI endpoints and _serialize helper.

Startup pin reads are patched, so no pins board, Data360, or Excel is needed.
The region/income abbreviation maps come from the autouse configure() fixture
(real reference) — configure() is patched to a no-op during main import so those
7-region / 5-income maps survive.
"""

import importlib
import sys

import numpy as np
import pandas as pd
import pytest

import src.data_inputs
import src.pin_store
import src.utils
from src.pin_store import Snapshot


@pytest.fixture(scope="module")
def main_module(analysis_data, analysis_ref):
    indicator_metadata = {
        "cereal_yield": {
            "direction": "higher_is_better", "sector": "Agriculture",
            "full_name": "Cereal yield (kg per hectare)",
            "sub_category": "Production", "label": "Cereal yield",
        },
        "water_stress_withdrawal_ratio": {
            "direction": "lower_is_better", "sector": "Water",
            "full_name": "Level of water stress: freshwater withdrawal as a proportion of available freshwater resources",
            "sub_category": "Water resources", "label": "Level of water stress",
        },
    }
    selection = ["cereal_yield", "water_stress_withdrawal_ratio"]
    # Mirrors production: the pin's records carry indicator_id, the metadata does not.
    records = [
        {"short_name": k, "indicator_id": f"ID_{k}", "full_name": v["full_name"],
         "sector": v["sector"], "direction": v["direction"],
         "sub_category": v["sub_category"], "label": v["label"]}
        for k, v in indicator_metadata.items()
    ]
    snap = Snapshot(
        data=analysis_data, ref=analysis_ref,
        indicator_metadata=indicator_metadata, selection=selection, records=records,
        generated_at="2026-07-15T00:00:00+00:00", extra={},
    )

    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(src.pin_store, "get_board", lambda: None)
        mp.setattr(src.pin_store, "read_snapshot", lambda board: snap)
        # Keep the real 7-region / 5-income maps from the autouse fixture.
        mp.setattr(src.data_inputs, "configure", lambda ref: None)
        mp.setattr(src.data_inputs, "load_aggregation_exclusions", lambda *a, **k: set())
        mp.setattr(src.utils, "MIN_COUNTRIES_FOR_LATEST", 2)

        if "main" in sys.modules:
            del sys.modules["main"]
        mod = importlib.import_module("main")
        yield mod

    sys.modules.pop("main", None)


@pytest.fixture
def client(main_module):
    from fastapi.testclient import TestClient
    return TestClient(main_module.app)


# ===================================================================
# _serialize helper
# ===================================================================

@pytest.fixture(scope="module")
def _serialize(main_module):
    return main_module._serialize


class TestSerialize:

    def test_nan_float(self, _serialize):
        assert _serialize(float("nan")) is None

    def test_normal_float(self, _serialize):
        assert _serialize(3.14) == 3.14

    def test_numpy_int(self, _serialize):
        result = _serialize(np.int64(42))
        assert result == 42 and isinstance(result, int)

    def test_numpy_float(self, _serialize):
        result = _serialize(np.float64(2.5))
        assert result == 2.5 and isinstance(result, float)

    def test_numpy_float_nan(self, _serialize):
        assert _serialize(np.float64("nan")) is None

    def test_dict_recursive(self, _serialize):
        assert _serialize({"a": np.int64(1), "b": float("nan")}) == {"a": 1, "b": None}

    def test_list_recursive(self, _serialize):
        assert _serialize([np.int64(1), float("nan"), "hello"]) == [1, None, "hello"]

    def test_dataframe_conversion(self, _serialize):
        df = pd.DataFrame([{"x": np.int64(1), "y": 2.0}])
        assert _serialize(df) == [{"x": 1, "y": 2.0}]

    def test_none_passthrough(self, _serialize):
        assert _serialize(None) is None


# ===================================================================
# API endpoints
# ===================================================================

class TestIndicatorsEndpoint:

    def test_returns_200(self, client):
        assert client.get("/indicators").status_code == 200

    def test_returns_records_with_expected_keys(self, client):
        data = client.get("/indicators").json()
        assert isinstance(data, list) and data
        assert {"short_name", "full_name", "sub_category"} <= set(data[0])

    def test_only_selected_indicators(self, client):
        names = {r["short_name"] for r in client.get("/indicators").json()}
        assert names == {"cereal_yield", "water_stress_withdrawal_ratio"}

    def test_serves_indicator_id_from_the_pin_records(self, client):
        # The report builds its Data360 links off this field; main.py must pass
        # records through untouched rather than projecting the value itself.
        data = client.get("/indicators").json()
        assert all(r["indicator_id"] == f"ID_{r['short_name']}" for r in data)

    def test_tolerates_records_published_without_indicator_id(self, main_module):
        # A pin published before cpf-data360-sync added the field: the key is
        # simply absent, startup is clean, and the report's guard renders plain
        # text. No null-filled column, which would defeat that guard.
        from fastapi.testclient import TestClient

        legacy = [{k: v for k, v in rec.items() if k != "indicator_id"}
                  for rec in main_module._indicator_records]
        with pytest.MonkeyPatch.context() as mp:
            mp.setattr(main_module, "_indicator_records", legacy)
            data = TestClient(main_module.app).get("/indicators").json()
        assert data and not any("indicator_id" in r for r in data)


class TestGetDataEndpoint:

    def test_returns_200(self, client):
        assert client.get("/get_data", params={"country": "PER"}).status_code == 200

    def test_response_has_four_keys(self, client):
        resp = client.get("/get_data", params={"country": "PER"})
        assert set(resp.json()) == {"values", "percentile_rank", "percentile_rank_sector_mean", "distance"}

    def test_unknown_country_returns_404(self, client):
        assert client.get("/get_data", params={"country": "ZZZ"}).status_code == 404

    def test_missing_country_param_returns_422(self, client):
        assert client.get("/get_data").status_code == 422

    def test_no_nan_in_json(self, client):
        text = client.get("/get_data", params={"country": "PER"}).text
        assert "NaN" not in text and "Infinity" not in text

    def test_distance_has_both_benchmark_types(self, client):
        distance = client.get("/get_data", params={"country": "PER"}).json()["distance"]
        assert {r["benchmark_type"] for r in distance} == {"income_group", "region"}


class TestReferenceEndpoints:

    def test_regions_returns_seven(self, client):
        data = client.get("/regions").json()
        assert len(data) == 7
        assert {"region_id", "region_name"} <= set(data[0])

    def test_income_groups_returns_five(self, client):
        data = client.get("/income_groups").json()
        assert len(data) == 5
        assert {"income_group_id", "income_group_name"} <= set(data[0])

    def test_countries_single_lookup(self, client):
        data = client.get("/countries", params={"country_code": "PER"}).json()
        assert len(data) == 1 and data[0]["country_code"] == "PER"
